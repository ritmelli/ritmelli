import asyncio
import json
import logging
import os
import secrets
import sys
import threading
import webbrowser
from collections.abc import Callable
from functools import partial
from http.client import HTTPConnection, HTTPResponse
from pathlib import Path
from queue import SimpleQueue
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock, call
from urllib.parse import urlsplit

import pytest
from aiohttp import web

from ritmelli.audio import run as audio
from ritmelli.audio.messages import AudioCommand, Load
from ritmelli.audio.run_test import Recorded
from ritmelli.diagnostics.journal import FILE
from ritmelli.kernel import Emit
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.machine import single_instance
from ritmelli.ports.sound_device import start as sound
from ritmelli.ports.sound_device.start import SoundSetup
from ritmelli.ports.voice_changer.voice_manifest import VoiceManifest
from ritmelli.ports.window import run as window
from ritmelli.sources import children
from ritmelli.storage.legacy import folder
from ritmelli.storage.shelf import run as shelf
from ritmelli.transports import run, run_log
from ritmelli.transports.run_log_test import undated

RUN_LOG = "in memory: \nsound started at music level 0.6\n"


def asked(address: str, method: str, path: str) -> HTTPResponse:
    connection = HTTPConnection(address, timeout=1)
    connection.request(method, path)
    return connection.getresponse()


def heard(events: HTTPResponse) -> Any:
    events.readline()
    said = json.loads(events.readline().removeprefix(b"data: "))
    events.readline()
    return said


def cold(_name: str, /) -> None:
    pass


def no_pedal(_manifest: VoiceManifest, _voices: Path, /) -> None:
    pass


class Quiet(Recorded):
    def __init__(self) -> None:
        super().__init__()
        self.now, self.loaded = None, threading.Event()
        self.setups: list[SoundSetup] = []

    def send(self, command: AudioCommand) -> None:
        super().send(command)
        if isinstance(command, Load):
            self.loaded.set()


def quiet(monkeypatch: pytest.MonkeyPatch, happened: list[object], /) -> Quiet:
    fake = Quiet()

    def started(post: Emit, setup: SoundSetup, /) -> Callable[[], None]:
        audio.attach(fake, post, fake.measure)
        fake.setups.append(setup)
        happened.append("sound started")
        return partial(happened.append, "sound stopped")

    monkeypatch.setattr(audio, "_attached", None)
    monkeypatch.setattr(children, "stopped", threading.Event())
    monkeypatch.setattr(sound, "start", started)
    monkeypatch.setattr(run, "pedal_of", no_pedal)
    monkeypatch.setattr(run, "home_adapters", list)
    return fake


@pytest.fixture
def first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[object]:
    done: list[object] = []

    def claim(name: str, /) -> str:
        return name

    def bring_forward(port: int, /) -> bool:
        raise AssertionError(f"the first app asked port {port} for a window")

    def show(url: str, title: str, data_folder: Path, _post: Emit, /) -> None:
        done.append((urlsplit(url).path, title, data_folder))

    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])
    monkeypatch.setattr(run, "PORT", 0)
    monkeypatch.setattr(single_instance, "claim", claim)
    monkeypatch.setattr(single_instance, "bring_forward", bring_forward)
    monkeypatch.setattr(webbrowser, "open", done.append)
    monkeypatch.setattr(window, "show", show)
    monkeypatch.setattr(run, "routed_address", lambda: None)
    return done


def test_the_assembly_on_port_0_serves_127_0_0_1_only_and_ends_its_streams_and_threads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def randbits(bits: int, /) -> int:
        return 2**bits - 1

    monkeypatch.setattr(secrets, "randbits", randbits)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    happened: list[object] = []
    quiet(monkeypatch, happened)
    before = set(threading.enumerate())
    running = run.served(0)
    monkeypatch.setattr(shelf, "delete_waiting", lambda: tuple(happened))
    started = set(threading.enumerate()) - before
    ours = {each for each in started if not isinstance(each, threading.Timer)}
    try:
        address = f"127.0.0.1:{running.port}"
        contract = asked(address, "GET", "/api/contract")
        events = asked(address, "GET", "/api/events")
        caps, now = heard(events), heard(events)
        listening = running.runner.addresses
    finally:
        running.close()
    assert capsys.readouterr().err == "sound started\nsound stopped\n"
    assert (contract.status, listening) == (200, [("127.0.0.1", running.port)])
    assert running.hosts == {address, f"localhost:{running.port}"}
    assert (caps["role"], now["state"]["queue"]["seed"]) == ("pc", 2**63 - 1)
    assert len(now["state"]["voice"]["effects"]) == 12
    closed = heard(events)["state"]["window"]["closing"]
    assert (closed, events.read(), running.loop.is_closed()) == (True, b"", True)
    for thread in ours:
        thread.join(1)
    assert {(thread.daemon, thread.is_alive()) for thread in ours} == {(True, False)}


def test_every_package_runs_for_real() -> None:
    mixed = run.mixed_executors()
    modes = {
        (effect.__module__.split(".")[1], each.run.__module__.rpartition(".")[2])
        for effect, each in mixed.items()
    }
    assert mixed.keys() == executors("mock", EFFECT_PACKAGES).keys()
    assert modes == {
        ("audio", "run"),
        ("storage", "run"),
        ("sources", "run"),
        ("ports", "run"),
    }


@pytest.mark.parametrize(("forward", "pages"), [(False, 1), (True, 0)])
def test_a_second_app_brings_the_first_forward_opens_its_page_or_takes_its_place(
    forward: bool,
    pages: int,
    tmp_path: Path,
    first: list[object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    claim = Mock(return_value=None)
    opens = ("/t/ritmelli/", "Ritmelli", tmp_path / "Ritmelli")

    def bring_forward(_port: int, /) -> bool:
        return forward

    monkeypatch.setattr(single_instance, "claim", claim)
    monkeypatch.setattr(single_instance, "bring_forward", bring_forward)
    assert run.main([]) == 0
    assert first == ["http://127.0.0.1:0/t/ritmelli/"] * pages
    assert list(folder.base().iterdir()) == []
    claim.side_effect = [None, "ours"]
    assert run.main([]) == 0
    assert first[pages:] == [opens] * pages
    assert claim.call_args_list == [call(run.INSTANCE)] * (2 + 2 * pages)
    claim.side_effect = [None, None, None, "ours"]
    monkeypatch.setattr(single_instance, "offer", Mock(return_value=True))
    assert [run.opened("saturday-0123") for _ in range(2)] == [0, 0]
    assert first[2 * pages :] == first[: 2 * pages]


def test_a_shutdown_reply_is_written_whole_before_the_keeper_stops(
    tmp_path: Path, first: list[object], monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "output"
    happened: list[str] = []
    waited: list[float | None] = []
    stopping = asyncio.Event()
    replies: SimpleQueue[tuple[int, Any]] = SimpleQueue()
    real_app, real_stop, real_shutdown = run.app, Keeper.stop, web.Server.shutdown

    def held_app(*given: Any) -> web.Application:
        made = real_app(*given)

        async def held(_request: web.Request, _response: web.StreamResponse) -> None:
            await stopping.wait()
            happened.append("replied")

        made.on_response_prepare.append(held)
        return made

    async def shutdown(server: web.Server, timeout: float | None = None) -> None:
        waited.append(timeout)
        stopping.set()
        await real_shutdown(server, timeout)

    def stop(keeper: Keeper) -> None:
        happened.append("stopped")
        real_stop(keeper)

    def shut_down(address: str) -> None:
        reply = asked(address, "POST", "/api/command/shutdown")
        replies.put((reply.status, json.loads(reply.read())))

    def show(url: str, title: str, data_folder: Path, post: Emit, /) -> None:
        keeps = getattr(post, "__func__", None)
        first.append(
            (urlsplit(url).path, title, data_folder, output.read_text("utf-8"), keeps)
        )
        threading.Thread(target=shut_down, args=(urlsplit(url).netloc,)).start()
        window.close_asked.wait(1)

    monkeypatch.setattr(run, "app", held_app)
    monkeypatch.setattr(web.Server, "shutdown", shutdown)
    monkeypatch.setattr(Keeper, "stop", stop)
    monkeypatch.setattr(window, "show", show)
    monkeypatch.setattr(window, "close_asked", threading.Event())
    with output.open("w", encoding="utf-8") as piped:
        monkeypatch.setattr(sys, "stdout", piped)
        assert run.main([]) == 0
    reply = replies.get(timeout=1)
    assert reply == (200, {"ok": True, "rev": 1, "data": None})
    assert (happened, waited, first) == (
        ["replied", "stopped"],
        [run.REPLY_WAIT],
        [("/t/ritmelli/", "Ritmelli", tmp_path / "Ritmelli", RUN_LOG, Keeper.post)],
    )


def test_with_no_console_the_output_and_the_errors_go_to_the_logs_of_the_data_folder(
    tmp_path: Path, first: list[object], monkeypatch: pytest.MonkeyPatch
) -> None:
    logs = tmp_path / "Ritmelli" / "logs"
    written: list[list[str]] = []
    at_exit: list[Callable[[], None]] = []
    pywebview = logging.getLogger("pywebview")
    monkeypatch.setattr(sys, "__stdout__", None)
    monkeypatch.setattr(run_log, "atexit", SimpleNamespace(register=at_exit.append))
    monkeypatch.setattr(pywebview.handlers[0], "formatter", None)
    for fails in (True, False):
        with open(os.devnull, "w") as swapped_by_pywebview:
            monkeypatch.setattr(sys, "stdout", swapped_by_pywebview)
            monkeypatch.setattr(sys, "stderr", swapped_by_pywebview)
            monkeypatch.setattr(pywebview.handlers[0], "stream", swapped_by_pywebview)
            assert run.main([]) == 0
        if fails:
            pywebview.warning("no WebView2")
            print("→", file=sys.stderr)
        at_exit.pop()()
        at_exit.pop()()
        written += [undated(logs / "run.log"), undated(logs / "run.err")]
    ran, failed = RUN_LOG.splitlines(), ["no WebView2", "→"]
    assert written == [ran, failed, ran, []]
    assert undated(logs / "run.previous.log") == ran
    assert undated(logs / "run.previous.err") == failed
    assert sorted(path.name for path in logs.iterdir()) == [
        FILE,
        "run.err",
        "run.log",
        "run.previous.err",
        "run.previous.log",
    ]
