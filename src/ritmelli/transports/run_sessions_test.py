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
from ritmelli.transports.run_link_test import INVITE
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
        for invite in (None, INVITE):
            running = run.served(0, invite)
            try:
                setup, ready = handed()
                address, headers = f"{run.HOST}:{setup.port}", {REMOTE: setup.remote}
                role = role_heard(asked(address, "GET", EVENTS, headers=headers))
                assert (role, ready()) == ("remote", False)
            finally:
                running.close()
            port, token = running.port, setup.remote
            ours = {"relay": RELAY, "app": "source", "port": port, "remote": token}
            assert setup._asdict() == {**ours, "abi": str(LAYOUT.parent)}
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
    snapshots = iter([Snapshot(1, State().put(each)) for each in given * 2])

    def snapshot(_keeper: Keeper) -> Snapshot:
        return next(snapshots)

    for invite in (None, INVITE):
        running = run.served(0, invite)
        try:
            _, ready = handed()
            with monkeypatch.context() as patched:
                patched.setattr(Keeper, "snapshot", snapshot)
                answers = [ready() for _ in given]
        finally:
            running.close()
        assert answers == [True, False] * len(states)


def test_the_exe_hands_the_version_its_recipe_wrote_and_the_ring_folder_it_carries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    internal = tmp_path / "Program Files" / "_internal"
    internal.mkdir(parents=True)
    (internal / "commit.txt").write_text(COMMIT, "ascii")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(internal.with_name("ritmelli.exe")))
    layout = run.sound_setup(DevicesState(), tmp_path).layout
    for version in ("0.900.12", "0.900.100", "1.2.0", "1.10.12"):
        (internal / "version.txt").write_text(version, "ascii")
        setup = run.session_setup(8123, "token-example", layout)
        ours = {"relay": RELAY, "app": version, "port": 8123, "remote": "token-example"}
        assert setup._asdict() == {**ours, "abi": str(internal / "microfone")}


@pytest.mark.usefixtures("first")
@pytest.mark.parametrize("shut_down", [False, True])
def test_the_close_waits_for_one_stop_of_the_session_first_with_the_app_still_answering(
    shut_down: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    happened: list[object] = []
    quiet(monkeypatch, happened)
    closer = threading.current_thread()

    def stopped() -> None:
        happened.append(threading.current_thread())
        with asked(address, "GET", EVENTS) as events:
            heard(events)
            happened.append(heard(events)["state"]["window"]["closing"])

    for invite in (None, INVITE):
        running = run.served(0, invite)
        address = f"{run.HOST}:{running.port}"
        monkeypatch.setattr(session, "stop", stopped)
        try:
            if shut_down:
                assert asked(address, "POST", "/api/command/shutdown").status == 200
        finally:
            running.close()
    assert happened == ["sound started", closer, shut_down, "sound stopped"] * 2
