import sys
import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from ritmelli.features.devices.state import DevicesState
from ritmelli.features.session.state import Current, Offer, SessionState
from ritmelli.kernel import State, message
from ritmelli.kernel.keeper import Keeper, Snapshot
from ritmelli.machine.build_test import COMMIT
from ritmelli.ports.invite.run import RELAY
from ritmelli.ports.session import run as session
from ritmelli.storage import disk
from ritmelli.storage.legacy import folder
from ritmelli.transports import run
from ritmelli.transports.events_test import EVENTS
from ritmelli.transports.http_local import REMOTE
from ritmelli.transports.mock_test import asked, role_heard
from ritmelli.transports.run_sound_test import LAYOUT
from ritmelli.transports.run_test import first as first
from ritmelli.transports.run_test import heard, quiet


def handed() -> tuple[session.Setup, Callable[[], bool]]:
    assert session.prepared is not None
    return session.prepared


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

    for saves in (True, False):
        if not saves:
            monkeypatch.setattr(disk, "write_bytes", full)
        running = run.served(0)
        try:
            setup, ready = handed()
            address, headers = f"{run.HOST}:{setup.port}", {REMOTE: setup.remote}
            role = role_heard(asked(address, "GET", EVENTS, headers=headers))
            assert (role, ready()) == ("remote", False)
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
    said = message("ritmelli.features.session", "session.ended.lost", name="There")
    offer = Offer("monday-0123456789abcdef", "Here")
    full = Offer(offer.invite, offer.place, "Someone", said)
    states = (
        SessionState(),
        SessionState(current=Current("Here", "connecting", voice=False)),
        SessionState(offer=Offer(offer.invite), current=Current("There", "on", False)),
        SessionState(True, True, offer, Current("There", "connecting", True), said),
        SessionState(True, True, full, Current("There", "lost", True, said), said),
    )
    given = [replace(each, ready=ready) for each in states for ready in (True, False)]
    snapshots = iter([Snapshot(1, State().put(each)) for each in given])

    def snapshot(_keeper: Keeper) -> Snapshot:
        return next(snapshots)

    running = run.served(0)
    try:
        _, ready = handed()
        with monkeypatch.context() as patched:
            patched.setattr(Keeper, "snapshot", snapshot)
            answers = [ready() for _ in given]
    finally:
        running.close()
    assert answers == [True, False] * len(states)


@pytest.mark.parametrize(
    ("files", "version"),
    [
        ({"version.txt": b"0.900.12", "commit.txt": COMMIT.encode()}, "0.900.12"),
        ({"version.txt": b"1.2.0", "commit.txt": COMMIT.encode()}, "1.2.0"),
        ({"version.txt": b"1.2.\xff", "commit.txt": COMMIT.encode()}, "source"),
        ({"version.txt": b"1.2.0"}, "source"),
    ],
)
def test_the_exe_hands_its_ring_folder_and_the_version_of_its_build_if_it_can_read_it(
    files: dict[str, bytes],
    version: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    internal = tmp_path / "_internal"
    internal.mkdir()
    for name, data in files.items():
        (internal / name).write_bytes(data)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "ritmelli.exe"))
    layout = run.sound_setup(DevicesState(), tmp_path).layout
    assert run.session_setup(8123, "token-example", layout) == session.Setup(
        RELAY, version, 8123, "token-example", str(internal / "microfone")
    )


@pytest.mark.usefixtures("first")
@pytest.mark.parametrize("shut_down", [False, True])
def test_the_close_waits_for_one_stop_of_the_session_first_with_the_app_still_answering(
    shut_down: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    happened: list[object] = []
    quiet(monkeypatch, happened)
    running = run.served(0)
    address = f"{run.HOST}:{running.port}"
    closer = threading.current_thread()

    def stopped() -> None:
        happened.append(threading.current_thread())
        with asked(address, "GET", EVENTS) as events:
            heard(events)
            happened.append(heard(events)["state"]["window"]["closing"])

    monkeypatch.setattr(session, "stop", stopped)
    try:
        if shut_down:
            assert asked(address, "POST", "/api/command/shutdown").status == 200
    finally:
        running.close()
    assert happened == ["sound started", closer, shut_down, "sound stopped"]
