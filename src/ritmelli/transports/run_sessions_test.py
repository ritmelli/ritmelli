import sys
from dataclasses import replace
from pathlib import Path

import pytest

from ritmelli.features.session.decline_session import DeclineSession
from ritmelli.features.session.state import SessionState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.invite.run import RELAY
from ritmelli.ports.session import run as session
from ritmelli.sources import children
from ritmelli.storage.legacy import folder
from ritmelli.transports import run
from ritmelli.transports.run_data_test import posted
from ritmelli.transports.run_sound_test import LAYOUT
from ritmelli.transports.run_test import asked, cold, heard, quiet


@pytest.mark.parametrize(
    ("files", "version"),
    [
        ({}, "source"),
        ({"version.txt": b"1.2.3", "commit.txt": b"0"}, "1.2.3"),
        ({"commit.txt": b"0"}, "unknown"),
        ({"version.txt": b"\xff", "commit.txt": b"0"}, "unknown"),
    ],
)
def test_the_session_port_gets_what_a_child_needs_to_reach_the_app_that_serves(
    files: dict[str, bytes],
    version: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    abi = LAYOUT.parent
    if files:
        shipped = tmp_path / "_internal"
        (shipped / "ui" / "src").mkdir(parents=True)
        for name, text in files.items():
            (shipped / name).write_bytes(text)
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(tmp_path / "ritmelli.exe"))
        abi = shipped / "microfone"
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])
    running = run.served(0, None)
    given = session.prepared
    running.close()
    token = (tmp_path / folder.NEW / "remote-token").read_text("ascii")
    assert given and given[0] == (RELAY, version, running.port, token, str(abi))


def test_the_session_port_is_ready_while_the_state_of_the_app_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def turn_on(_command: DeclineSession, state: State, /) -> Outcome[Result]:
        return Outcome(state.put(replace(state[SessionState], ready=True)))

    monkeypatch.setattr(DeclineSession, "apply", turn_on)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])
    running = run.served(0, None)
    try:
        assert session.prepared
        _, ready = session.prepared
        told = [ready()]
        posted(f"127.0.0.1:{running.port}", "decline_session", {})
        told.append(ready())
    finally:
        running.close()
    assert told == [False, True]


def test_closing_ends_the_session_once_while_the_app_still_answers_that_it_is_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    closing: list[bool] = []
    stop = session.stop

    def stopped() -> None:
        stop()
        events = asked(address, "GET", "/api/events")
        _, now = heard(events), heard(events)
        closing.append(now["state"]["window"]["closing"])

    monkeypatch.setattr(session, "stop", stopped)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])
    running = run.served(0, None)
    address = f"127.0.0.1:{running.port}"
    running.close()
    assert closing == [False]
