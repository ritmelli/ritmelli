import json
import sys
from queue import SimpleQueue
from typing import Any
from unittest.mock import DEFAULT, MagicMock

import pytest

from ritmelli.kernel import Event
from ritmelli.ports.process.child import Child, open_child
from ritmelli.ports.session import run
from ritmelli.ports.session.effects import (
    CloseSession,
    OpenSession,
    SessionEnded,
    SessionLinked,
    SessionLost,
    SessionVoiceChanged,
    SetSessionVoice,
)
from ritmelli.ports.session.run import open_session

INVITE = "saturday-0123456789abcdef"
ASKED = OpenSession(INVITE, voice=True, lane="session.link")
RELAY = "https://relay.example"
TOKEN = "-Token_Example-0123456789-abcdefghijklmnop_"
SETUP = run.Setup(relay=RELAY, app="1.2.3", port=8123, remote=TOKEN, abi=r"José\abi")
NAMES = ("relay", "app", "port", "remote", "abi", "invite", "voice")
QUIET = "import sys; sys.stdin.read()"
DEAF = "import time; print('linked', flush=True); time.sleep(10)"
COPIES = """
import sys
for line in sys.stdin:
    print("voice", line.encode().hex(), flush=True)
sys.exit(3 if line == "stop\\n" else 0)
"""
pytestmark = pytest.mark.timeout(20)


class Opened(list[Child]):
    """Each child is a real process, with a script in the place of the app."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        super().__init__()
        self.given: list[tuple[list[str], float | None]] = []
        self.events = SimpleQueue[Any]()
        monkeypatch.setattr(run, "open_child", self.open)
        monkeypatch.setattr(run, "session_children", [])
        monkeypatch.setattr(run, "prepared", (SETUP._replace(port=1), bool))
        run.prepare(setup=SETUP, ready=lambda: True)

    def open(self, argv: list[str], *rest: Any) -> Child:
        assert [child for child in self if child.wait(0) is None] == []
        self.given.append((argv, rest[-1]))
        self.append(open_child([sys.executable, "-c", self.script, *argv[3:]], *rest))
        return self[-1]

    def ask(self, invite: str = INVITE, voice: bool = True) -> None:
        asked = OpenSession(invite, voice, lane="session.link" if voice else None)
        run.open_session(asked, lambda event: self.events.put((event, asked)))

    def start(self, script: str, invite: str = INVITE, voice: bool = True) -> Child:
        self.script = script
        self.ask(invite, voice)
        return self[-1]

    def heard(self) -> Any:
        event, asked = self.events.get(timeout=10)
        assert event.of is asked
        return event

    def copied(self) -> str:
        return bytes.fromhex(self.heard().blocked).decode()

    def close(self) -> None:
        run.close_session(CloseSession(), self.events.put)


def test_with_no_setup_a_session_ends_once_as_off() -> None:
    asked = OpenSession(INVITE, voice=True)
    events: list[Event] = []
    open_session(asked, events.append)
    assert events == [SessionEnded(asked, "off")]


def test_not_ready_or_with_the_app_closing_a_session_is_off_with_no_child(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    opened = Opened(monkeypatch)
    ready = iter((False, True, False, True))
    run.prepare(SETUP, lambda: next(ready))
    opened.ask()
    first = opened.start(QUIET)
    opened.ask()
    other = opened.start(QUIET)
    run.session_children[0].child = MagicMock(wraps=other, wait=lambda _=0: run.stop())
    opened.ask()
    assert [opened.heard() for _ in range(3)] == [SessionEnded(ASKED, "off")] * 3
    assert (opened, capfd.readouterr()) == ([first, other], ("", ""))
    late = Opened(monkeypatch)
    last = late.start(QUIET)
    run.session_children[0].child = MagicMock(wraps=last, wait=lambda _=0: late.ask())
    run.stop()
    assert (late.heard(), late) == (SessionEnded(ASKED, "off"), [last])


def test_no_event_of_a_session_shows_its_invite() -> None:
    asked = OpenSession(INVITE, voice=True)
    events = [
        SessionLinked(asked),
        SessionLost(asked),
        SessionVoiceChanged(asked, "closed"),
        SessionEnded(asked, "failed"),
    ]
    assert [event for event in events if INVITE in repr(event)] == []


def test_the_child_gets_its_setup_in_the_first_line_and_none_of_it_in_the_argument(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch)
    for invite, voice in ((INVITE, True), ("-Sunday_" * 8, False)):
        opened.start(COPIES, invite, voice)
        for on in (True, False):
            run.set_session_voice(SetSessionVoice(on), opened.events.put)
        given = dict(zip(NAMES, (*SETUP, invite, voice), strict=True))
        assert json.loads(opened.copied().encode("ascii")) == given
        assert [opened.copied(), opened.copied()] == ["voice on\n", "voice off\n"]
        opened.close()
    argv = [sys.executable, "-m", "ritmelli.app", "--session"]
    assert opened.given == [(argv, None)] * 2


def test_each_line_gives_its_event_until_the_end_and_an_unknown_one_logs_no_text(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    opened = Opened(monkeypatch)
    lines = ("linked", "lost", "linked", "voice open", "voice late", "ended host_left")
    junk = ("", "Linked", f"{INVITE} open")
    for told in ((*junk, *lines) * 2, ["ended limit"], ["linked"], (), ["ended later"]):
        opened.start(QUIET)
        [session_child] = run.session_children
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


def test_a_close_and_the_next_session_say_stop_the_app_closing_does_not_and_all_end_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch)
    for leaves in (lambda: None, opened.close, run.stop):
        opened.start(COPIES)
        assert opened.copied()
        leaves()
    assert [child.wait(0) for child in opened] == [3, 3, 0]

    def opens_as_the_app_closes(*given: Any) -> Child:
        run.stop()
        opening = opened.open(*given)
        assert opened.heard() == SessionLinked(ASKED)
        return opening

    run.prepare(SETUP, lambda: True)
    monkeypatch.setattr(run, "open_child", opens_as_the_app_closes)
    assert opened.start("print('linked', flush=True)" + COPIES).wait(0) == 0
    run.prepare(SETUP, lambda: True)
    stuck = opened.start(DEAF)
    assert (stuck.wait(0) is None, stuck.cause) == (False, "late")
    run.prepare(SETUP, lambda: True)
    monkeypatch.setattr(run, "open_child", opened.open)
    monkeypatch.setattr(run, "session_children", children := MagicMock(wraps=[]))
    children.append.side_effect = lambda _=0: run.stop() or DEFAULT
    assert opened.start(COPIES).wait(0) == 0
