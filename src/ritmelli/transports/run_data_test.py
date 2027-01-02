import asyncio
import json
import logging
import shutil
import threading
from collections.abc import Callable, Mapping
from concurrent.futures import Future
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest

from ritmelli.audio.effects import PositionRead, ReadPosition
from ritmelli.audio.run import meter
from ritmelli.features.library.state import CoversDue, LibraryState
from ritmelli.features.mix.state import SoundStarted
from ritmelli.features.voice.ops.options import options
from ritmelli.features.voice.state import VoiceSoundStarted
from ritmelli.health import shelf_gone, watch
from ritmelli.kernel import Effect, Emit, Event, Role
from ritmelli.kernel.codec import Json
from ritmelli.kernel.effect import Executor, executors
from ritmelli.kernel.keeper import Keeper, Reply
from ritmelli.machine import setup_choice, single_instance
from ritmelli.machine.aftermath import start as aftermath
from ritmelli.machine.build import Build
from ritmelli.machine.setup_choice import Refusal
from ritmelli.machine.watch import start as stall_watch
from ritmelli.ports.window import run as window
from ritmelli.reports import consent
from ritmelli.reports import start as reports
from ritmelli.reports.compose_test import waiting
from ritmelli.reports.installation import Installation
from ritmelli.reports.installation_test import YES
from ritmelli.reports.start_test import BUILT, NOWHERE
from ritmelli.sources import children, mock
from ritmelli.sources.effects import FindSimilar
from ritmelli.storage.legacy import folder
from ritmelli.transports import run
from ritmelli.transports.run_journal_test import told
from ritmelli.transports.run_test import asked, cold, heard, quiet
from ritmelli.transports.run_test import first as first

V070 = Path(__file__).parents[1] / "storage" / "legacy" / "fixtures" / "v0.7.0"


def sent(address: str, name: str, args: dict[str, str]) -> HTTPConnection:
    connection = HTTPConnection(address, timeout=1)
    connection.request("POST", f"/api/command/{name}", json.dumps(args))
    return connection


def posted(address: str, name: str, args: dict[str, str]) -> None:
    sent(address, name, args).getresponse().read()


def test_a_setting_of_the_data_folder_joins_the_voice_effects_and_a_note_goes_to_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    library = tmp_path / "Ritmelli" / "library"
    library.mkdir(parents=True)
    values = {"voice.monitor_volume": 0.3, "mix.gone": 1}
    settings = {"version": 1, "values": values}
    (library / "settings.json").write_text(json.dumps(settings), "utf-8")
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])
    running = run.served(0, None)
    try:
        events = asked(f"127.0.0.1:{running.port}", "GET", "/api/events")
        voice = (heard(events), heard(events))[1]["state"]["voice"]
    finally:
        running.close()
    assert (voice["monitor_volume"], len(voice["effects"])) == (0.3, len(options()))
    assert capsys.readouterr().err == (
        "setting mix.gone: no slice has this field."
        " It is left out of the state, and the file keeps it.\n"
    )


def test_a_yes_with_no_code_stays_from_the_source_and_a_build_asks_it_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    texts, library = tmp_path / consent.TEXTS, tmp_path / "Ritmelli" / "library"
    texts.parent.mkdir(parents=True)
    texts.write_text('["usage.version"]\nen = "4"\npt = "4"\n', encoding="utf-8")
    library.mkdir(parents=True)
    values = {"telemetry.choice": "on", "telemetry.text_version": "4"}
    settings = json.dumps({"version": 1, "values": values})
    (library / "settings.json").write_text(settings, "utf-8")
    monkeypatch.setattr(run, "ui_folder", lambda: tmp_path)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])

    def opened(refused: Refusal | None) -> object:
        monkeypatch.setattr(setup_choice, "refusal", lambda: refused)
        running = run.served(0, None)
        try:
            events = asked(f"127.0.0.1:{running.port}", "GET", "/api/events")
            return (heard(events), heard(events))[1]["state"]["telemetry"]["choice"]
        finally:
            running.close()

    assert [opened(None), opened(None)] == ["on", "on"]
    made = Build("0.900.1", "c0", "test")
    for build in (Mock(side_effect=OSError), Mock(return_value=made)):
        monkeypatch.setattr(run, "build", build)
        assert opened(None) is None
    assert opened(Refusal("3", None)) == "off"
    Installation(tmp_path / "Ritmelli" / "reports").draw(lambda: True)
    assert opened(None) == "on"


@pytest.mark.parametrize("shut_down", [False, True])
def test_a_window_closed_by_hand_or_by_shutdown_saves_the_position_before_the_stop(
    shut_down: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree(V070, tmp_path, dirs_exist_ok=True)
    library = tmp_path / "Ritmelli" / "library"
    replies: list[tuple[str, Role, Future[Reply]]] = []
    stopped: list[list[tuple[str, Role, bool]]] = []
    real_mixed, real_submit, real_stop = run.mixed_executors, Keeper.submit, Keeper.stop

    def late(effect: ReadPosition, emit: Emit, /) -> None:
        threading.Timer(0.3, emit, (PositionRead(effect, 0.0),)).start()

    def mixed() -> dict[type[Effect], Executor]:
        made = {**real_mixed(), **executors("mock", ("ritmelli.audio",))}
        similar = made[FindSimilar]._replace(run=mock.find_similar)
        return {
            **made,
            ReadPosition: made[ReadPosition]._replace(run=late),
            FindSimilar: similar,
        }

    def submit(
        keeper: Keeper, name: str, args: Mapping[str, Json], role: Role, id_: str, /
    ) -> Future[Reply]:
        reply = real_submit(keeper, name, args, role, id_)
        replies.append((name, role, reply))
        return reply

    def stop(keeper: Keeper) -> None:
        stopped.append([(name, role, reply.done()) for name, role, reply in replies])
        real_stop(keeper)

    def claim(name: str, /) -> str:
        return name

    def show(url: str, _title: str, _data_folder: Path, _post: Emit, /) -> None:
        address = urlsplit(url).netloc
        events = asked(address, "GET", "/api/events")
        heard(events)
        posted(address, "play", {"id": "fixture0007"})
        while heard(events)["state"]["playback"]["status"] != "playing":
            pass
        if shut_down:
            posted(address, "shutdown", {})

    monkeypatch.setattr(run, "PORT", 0)
    monkeypatch.setattr(run, "routed_address", lambda: None)
    monkeypatch.setattr(run, "mixed_executors", mixed)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])
    monkeypatch.setattr(single_instance, "claim", claim)
    monkeypatch.setattr(window, "show", show)
    monkeypatch.setattr(Keeper, "submit", submit)
    monkeypatch.setattr(Keeper, "stop", stop)
    assert run.main([]) == 0
    assert stopped == [[("play", Role.PC, True), ("shutdown", Role.PC, True)]]
    saved = json.loads((library / "shelf.json").read_text("utf-8"))["records"][0]
    assert (saved["id"], saved["last_position"]) == ("fixture0007", 0.0)


def test_the_sources_and_the_sound_start_before_the_keeper_and_stop_after_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    happened: list[object] = []
    real_start, real_stop, real_post = Keeper.start, Keeper.stop, Keeper.post

    def start(keeper: Keeper) -> None:
        happened.append("keeper started")
        real_start(keeper)

    def stop(keeper: Keeper) -> None:
        happened.append("keeper stopped")
        real_stop(keeper)

    def post(keeper: Keeper, event: Event, /) -> None:
        happened.append(event)
        real_post(keeper, event)

    def read(data_folder: Path, /) -> Callable[[], None]:
        assert data_folder == tmp_path / "Ritmelli"
        happened.append("aftermath started")
        return lambda: happened.append("aftermath stopped")

    def stall_watched(loop: asyncio.AbstractEventLoop, /) -> Callable[[], None]:
        threads = str(threading.enumerate())
        happened.append(("stall watch started", "run_until_complete" in threads))
        return lambda: happened.append(("stall watch stopped", loop.is_closed()))

    def watched(
        snapshot: object, read: object, data_folder: Path, /
    ) -> Callable[[], None]:
        kept = getattr(snapshot, "__func__", None)
        happened.append(("watch started", kept, read, data_folder))
        return lambda: happened.append("watch stopped")

    def counted(shown: LibraryState, data_folder: Path, /) -> None:
        happened.append(("shelf counted", shown, data_folder))

    library = tmp_path / "Ritmelli" / "library"
    library.mkdir(parents=True)
    (library / "library.json").write_text("cut", "utf-8")
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(shelf_gone, "check", counted)
    monkeypatch.setattr(run, "download_into", happened.append)
    monkeypatch.setattr(children, "warm", happened.append)
    monkeypatch.setattr(children, "close", lambda: happened.append("closed"))
    quiet(monkeypatch, happened)
    monkeypatch.setattr(Keeper, "start", start)
    monkeypatch.setattr(Keeper, "stop", stop)
    monkeypatch.setattr(Keeper, "post", post)
    monkeypatch.setattr(aftermath, "start", read)
    monkeypatch.setattr(stall_watch, "start", stall_watched)
    monkeypatch.setattr(watch, "start", watched)
    run.served(0, None).close()
    shown = LibraryState(unread=("library/library.json",))
    assert happened == [
        ("shelf counted", shown, tmp_path / "Ritmelli"),
        library,
        "youtube",
        "sound started",
        SoundStarted(),
        VoiceSoundStarted(),
        "keeper started",
        "aftermath started",
        ("watch started", Keeper.snapshot, meter, tmp_path / "Ritmelli"),
        CoversDue(),
        ("stall watch started", True),
        "keeper stopped",
        ("stall watch stopped", True),
        "watch stopped",
        "aftermath stopped",
        "sound stopped",
        "closed",
    ]


def test_an_error_nobody_caught_while_the_app_runs_is_a_fault_and_opens_a_report(
    first: list[object], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reports_folder = tmp_path / "Ritmelli" / "reports"
    Installation(reports_folder).draw(lambda: True)
    monkeypatch.setattr(consent, "text", Mock(return_value="3"))
    monkeypatch.setattr(consent, "started", Mock(return_value=YES))
    monkeypatch.setattr(reports, "build", lambda: BUILT)
    monkeypatch.setattr(reports, "DSN", {"test": NOWHERE})

    def show(*_: object) -> None:
        logging.getLogger("aiohttp.server").error("x", exc_info=LookupError())

    monkeypatch.setattr(window, "show", show)
    assert run.main([]) == 0
    faults = [each["where"] for each in told(tmp_path) if each["kind"] == "fault"]
    assert faults == ["aiohttp.server"]
    [report] = waiting(reports_folder)
    assert report["opened"]["where"] == "aiohttp.server"
