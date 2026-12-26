import json
import sys
from queue import SimpleQueue
from typing import Any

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
ASKED = OpenSession(INVITE, voice=True)
SETUP = run.Setup("https://relay.example", "1.2.3", 8123, "token-example", r"José\abi")
QUIET = "import sys; sys.stdin.read()"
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
        self.script = ""
        self.asked: list[tuple[list[str], float | None]] = []
        self.events = SimpleQueue[Event]()
        monkeypatch.setattr(run, "open_child", self.open)
        monkeypatch.setattr(run, "session_children", [])
        monkeypatch.setattr(run, "prepared", None)
        run.prepare(SETUP, lambda: True)

    def open(self, argv: list[str], *rest: Any) -> Child:
        assert [child for child in self if child.wait(0) is None] == []
        self.asked.append((argv, rest[-1]))
        self.append(open_child([sys.executable, "-c", self.script], *rest))
        return self[-1]

    def start(self, script: str, asked: OpenSession = ASKED) -> Child:
        self.script = script
        run.open_session(asked, self.events.put)
        return self[-1]

    def heard(self) -> Event:
        return self.events.get(timeout=10)

    def copied(self) -> str:
        event = self.heard()
        assert isinstance(event, SessionVoiceChanged)
        return bytes.fromhex(str(event.blocked)).decode()

    def close(self) -> None:
        run.close_session(CloseSession(), self.events.put)


def test_the_run_mode_ends_each_session_as_off_and_links_none() -> None:
    asked = OpenSession(INVITE, voice=True)
    events: list[Event] = []
    open_session(asked, events.append)
    assert events == [SessionEnded(asked, "off")]


def test_not_ready_or_with_the_app_closing_a_session_is_off_with_no_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch)
    ready = iter((False, True, True))
    run.prepare(SETUP, lambda: next(ready))
    run.open_session(ASKED, opened.events.put)
    first = opened.start(QUIET)
    monkeypatch.setattr(first, "wait", lambda timeout=0: run.stop())
    run.open_session(ASKED, opened.events.put)
    assert [opened.heard(), opened.heard()] == [SessionEnded(ASKED, "off")] * 2
    assert opened == [first]
    late = Opened(monkeypatch)
    last = late.start(QUIET)
    monkeypatch.setattr(last, "wait", lambda timeout=0: late.start(QUIET))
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
    for voice in (True, False):
        opened.start(COPIES, OpenSession(INVITE, voice))
        for on in (True, False):
            run.set_session_voice(SetSessionVoice(on), opened.events.put)
        asked = {**SETUP._asdict(), "invite": INVITE, "voice": voice}
        assert json.loads(opened.copied().encode("ascii")) == asked
        assert [opened.copied(), opened.copied()] == ["voice on\n", "voice off\n"]
        opened.close()
    argv = [sys.executable, "-m", "ritmelli.app", "--session"]
    assert opened.asked == [(argv, None)] * 2


def test_each_line_gives_its_event_until_the_end_and_an_unknown_one_logs_no_text(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    opened = Opened(monkeypatch)
    lines = ("linked", "lost", "linked", "voice open", "voice late", "ended host_left")
    unknown = ["", "voice", "ended", f"{INVITE} open", *{f"{x} {x}" for x in lines}]
    for told in ((*unknown, *lines) * 2, ("ended limit",), ("ended later",), ()):
        opened.start(QUIET)
        [session_child] = run.session_children
        for line in (*told, None, None):
            session_child.heard(line)
        opened.close()
    assert [opened.heard() for _ in range(opened.events.qsize())] == [
        SessionLinked(ASKED),
        SessionLost(ASKED),
        SessionLinked(ASKED),
        SessionVoiceChanged(ASKED, None),
        SessionVoiceChanged(ASKED, "late"),
        SessionEnded(ASKED, "host_left"),
        SessionEnded(ASKED, "limit"),
        SessionEnded(ASKED, "failed"),
        SessionEnded(ASKED, "crashed"),
    ]
    assert capsys.readouterr().err == "session: unknown line\n" * 2 * len(unknown)


def test_a_close_and_the_next_session_say_stop_the_app_closing_does_not_and_all_end_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch)
    opened.start(COPIES)
    assert opened.copied()
    opened.start(COPIES)
    assert opened.copied()
    opened.close()
    opened.start(COPIES)
    assert opened.copied()
    run.stop()
    assert [child.wait(0) for child in opened] == [3, 3, 0]

    def opens_as_the_app_closes(*given: Any) -> Child:
        run.stop()
        opening = opened.open(*given)
        assert opened.heard() == SessionLinked(ASKED)
        return opening

    run.prepare(SETUP, lambda: True)
    monkeypatch.setattr(run, "open_child", opens_as_the_app_closes)
    assert opened.start("print('linked', flush=True)" + COPIES).wait(0) == 0
