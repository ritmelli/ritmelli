import json
import sys
import threading
import time
from queue import SimpleQueue
from typing import Any
from unittest.mock import MagicMock, call

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.ports.process.child import Child, open_child
from ritmelli.ports.session import run
from ritmelli.ports.session.effects import (
    OpenSession,
    SessionEnded,
    SessionLinked,
    SessionLost,
    SessionVoiceChanged,
)
from ritmelli.ports.session.run import SessionChild
from ritmelli.ports.session.run_test import INVITE

ASKED = OpenSession(INVITE, voice=True, lane="session.link")
TOKEN = "-Token_Example-0123456789-abcdefghijklmnop_"
FIRST_LINE = json.dumps({"invite": INVITE, "remote": TOKEN})
QUIET = "import sys; sys.stdin.read()"
DEAF = "import time; print('linked', flush=True); time.sleep(10)"
SPILLS = """
import sys
from ritmelli import diagnostics
diagnostics.to_stderr()
given, _ = sys.stdin.readline(), sys.stdin.readline()
print(given, end="")
sys.stderr.write(given + "linked\\n")
diagnostics.fault(ValueError(given), "link")
"""
pytestmark = pytest.mark.timeout(20)


class Opened(list[Child]):
    """Each child is a real process, with a script in the place of the app."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        super().__init__()
        self.given: list[tuple[list[str], float | None]] = []
        self.events = SimpleQueue[Any]()
        monkeypatch.setattr(run, "open_child", self.open)

    def open(self, argv: list[str], *rest: Any) -> Child:
        self.given.append((argv, rest[-1]))
        self.append(open_child([sys.executable, "-c", self.script, *argv[3:]], *rest))
        return self[-1]

    def start(self, script: str) -> SessionChild:
        self.script = script
        asked = OpenSession(INVITE, voice=True, lane="session.link")
        return SessionChild(asked, lambda event: self.events.put((event, asked)))

    def heard(self) -> Any:
        event, asked = self.events.get(timeout=10)
        assert event.of is asked
        return event


def test_each_line_gives_its_event_until_the_end_and_an_unknown_one_logs_no_text(
    monkeypatch: pytest.MonkeyPatch, recorded: Told, capfd: pytest.CaptureFixture[str]
) -> None:
    opened = Opened(monkeypatch)
    lines = ("linked", "lost", "linked", "voice open", "voice late", "ended host_left")
    junk = ("", "Linked", f"{INVITE} open")
    for told in ((*junk, *lines) * 2, ["ended limit"], ["linked"], (), ["ended later"]):
        session_child = opened.start(QUIET)
        for line in (*told, None, None):
            session_child.heard(line)
    assert opened[-1].wait(5) == 0
    assert [opened.heard() for _ in range(opened.events.qsize())] == [
        SessionLinked(ASKED),
        SessionLost(ASKED),
        SessionLinked(ASKED),
        SessionVoiceChanged(ASKED, None),
        SessionVoiceChanged(ASKED, "late"),
        *[SessionEnded(ASKED, reason) for reason in ("host_left", "limit")],
        SessionLinked(ASKED),
        *[SessionEnded(ASKED, reason) for reason in ("crashed", "crashed", "failed")],
    ]
    assert capfd.readouterr() == ("", "session: unknown line\n" * 2 * len(junk))
    assert recorded == []


def test_a_child_that_is_gone_at_once_ends_the_session_as_crashed(
    monkeypatch: pytest.MonkeyPatch, recorded: Told, capfd: pytest.CaptureFixture[str]
) -> None:
    opened = Opened(monkeypatch)
    opened.start("pass")
    assert opened.heard() == SessionEnded(ASKED, "crashed")
    assert (opened.events.empty(), *capfd.readouterr()) == (True, "", "")
    assert recorded == []


def test_a_child_that_quits_crashes_once_and_what_it_spills_stays_out_of_the_log(
    monkeypatch: pytest.MonkeyPatch, recorded: Told, capfd: pytest.CaptureFixture[str]
) -> None:
    opened = Opened(monkeypatch)
    unsent = MagicMock(wraps=SimpleQueue[str | None]())
    monkeypatch.setattr(run, "SimpleQueue", {str | None: lambda: unsent})
    before = set(threading.enumerate())
    session_child = opened.start(SPILLS)
    started = set(threading.enumerate()) - before
    [quits] = opened
    monkeypatch.setattr(quits, "close", closed := MagicMock())
    for line in (FIRST_LINE, "voice on"):
        session_child.unsent.put(line)
    assert opened.heard() == SessionEnded(ASKED, "crashed")
    for each in started:
        each.join(5)
    assert not [t for t in started if not t.daemon or t.is_alive() or INVITE in t.name]
    session_child.leave("stop")
    assert (closed.mock_calls, opened.events.empty()) == ([call()], True)
    assert (quits.wait(0), unsent.get.mock_calls) == (0, [call()] * 3)
    out, mixed = capfd.readouterr()
    assert (out, sorted(mixed)) == ("", sorted("session: unknown line\n" * 3))
    [fault] = recorded
    assert (fault["process"], fault["where"]) == ("session", "link")
    assert [text for text in (INVITE, TOKEN) if text in repr(recorded)] == []


def test_a_child_whose_writer_does_not_start_is_ended_and_no_end_comes_from_it(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    before = set(threading.enumerate())
    opened, refused = Opened(monkeypatch), RuntimeError("can't start new thread")

    def open_and_refuse(*given: Any) -> Child:
        child = opened.open(*given)
        assert opened.heard() == SessionLinked(ASKED)
        time.sleep(0.5)
        monkeypatch.setattr(threading.Thread, "start", MagicMock(side_effect=refused))
        return child

    monkeypatch.setattr(run, "open_child", open_and_refuse)
    with pytest.raises(RuntimeError) as raised:
        opened.start(DEAF.replace("linked", "linked\\nended failed"))
    assert (raised.value is refused, opened[0].wait(0) is None) == (True, False)
    with pytest.raises(ValueError, match="closed file"):
        opened[0].send("")
    while set(threading.enumerate()) - before:
        time.sleep(0.01)
    assert (opened.events.empty(), recorded) == (True, [])
