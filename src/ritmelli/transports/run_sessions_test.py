import sys
from collections.abc import Callable
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path

import pytest

from ritmelli.features.devices.state import DevicesState
from ritmelli.features.session.state import SessionState
from ritmelli.kernel import State
from ritmelli.kernel.keeper import Keeper, Snapshot
from ritmelli.machine.build_test import COMMIT
from ritmelli.ports.invite.run import RELAY
from ritmelli.ports.session import run as session
from ritmelli.ports.session.effects import SessionLinked
from ritmelli.ports.session.run_test import ASKED, Opened
from ritmelli.storage import disk
from ritmelli.storage.legacy import folder
from ritmelli.transports import run
from ritmelli.transports.events_test import EVENTS
from ritmelli.transports.http_local import REMOTE
from ritmelli.transports.run_sound_test import LAYOUT, saved
from ritmelli.transports.run_test import asked, heard, quiet
from ritmelli.transports.run_test import first as first

ASKS_THE_APP_AT_THE_END = f"""
import json, sys
from http.client import HTTPConnection
given = json.loads(sys.stdin.readline())
app = HTTPConnection("127.0.0.1", given["port"], timeout=1)
print("linked", flush=True)
if sys.stdin.read() == "":
    app.request("GET", "/api/contract", headers={{"{REMOTE}": given["remote"]}})
    sys.exit(app.getresponse().status)
"""


def handed() -> tuple[session.Setup, Callable[[], bool]]:
    assert session.prepared is not None
    return session.prepared


def role_of(setup: session.Setup) -> str:
    with closing(HTTPConnection(run.HOST, setup.port, timeout=1)) as client:
        client.request("GET", EVENTS, headers={REMOTE: setup.remote})
        with client.getresponse() as events:
            return heard(events)["role"]


@pytest.mark.usefixtures("first")
def test_each_start_hands_the_session_port_the_relay_and_the_way_back_to_this_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / folder.NEW / "remote-token"
    write_bytes = disk.write_bytes

    def full(path: Path, data: bytes, /) -> None:
        if path == file:
            raise OSError
        write_bytes(path, data)

    for saves in (True, True, False):
        if not saves:
            monkeypatch.setattr(disk, "write_bytes", full)
        running = run.served(0)
        try:
            setup, ready = handed()
            assert (role_of(setup), ready()) == ("remote", False)
        finally:
            running.close()
        abi = str(LAYOUT.parent)
        port, token = running.port, setup.remote
        assert setup == session.Setup(RELAY, "source", port, token, abi)
        assert (file.read_text("ascii") == token) is saves


@pytest.mark.usefixtures("first")
def test_the_session_port_reads_in_the_state_of_now_whether_the_app_is_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    states = iter((SessionState(ready=True), SessionState(voice_ready=True)))

    def snapshot(_keeper: Keeper) -> Snapshot:
        return Snapshot(1, State().put(next(states)))

    running = run.served(0)
    try:
        _, ready = handed()
        with monkeypatch.context() as patched:
            patched.setattr(Keeper, "snapshot", snapshot)
            answers = [ready(), ready()]
    finally:
        running.close()
    assert answers == [True, False]


@pytest.mark.parametrize("version", ["0.900.12", "1.2.0"])
def test_the_exe_hands_the_version_its_recipe_wrote_and_the_ring_folder_it_carries(
    version: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    internal = tmp_path / "_internal"
    internal.mkdir()
    (internal / "version.txt").write_text(version, "ascii")
    (internal / "commit.txt").write_text(COMMIT, "ascii")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "ritmelli.exe"))
    layout = run.sound_setup(DevicesState(), tmp_path).layout
    assert run.session_setup(8123, "token-example", layout) == session.Setup(
        RELAY, version, 8123, "token-example", str(internal / "microfone")
    )


@pytest.mark.usefixtures("first")
@pytest.mark.timeout(20)
@pytest.mark.parametrize("shut_down", [False, True])
def test_the_close_ends_the_session_once_and_first_with_the_app_still_answering_it(
    shut_down: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    happened: list[object] = []
    quiet(monkeypatch, happened)
    saved(tmp_path, {"session.ready": True})
    opened = Opened(monkeypatch)
    running = run.served(0)
    address = f"{run.HOST}:{running.port}"
    stop = session.stop

    def stopped() -> None:
        with asked(address, "GET", EVENTS) as events:
            heard(events)
            happened.append(heard(events)["state"]["window"]["closing"])
        stop()

    monkeypatch.setattr(session, "stop", stopped)
    try:
        child = opened.start(ASKS_THE_APP_AT_THE_END)
        assert opened.heard() == SessionLinked(ASKED)
        if shut_down:
            assert asked(address, "POST", "/api/command/shutdown").status == 200
    finally:
        running.close()
    assert happened == ["sound started", shut_down, "sound stopped"]
    assert child.wait(0) == 200
