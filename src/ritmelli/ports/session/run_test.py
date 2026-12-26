import json
import sys

import pytest

from ritmelli.kernel import Event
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
from ritmelli.ports.voice_changer.run_test import Child, Heard, Journal

INVITE = "saturday-0123456789abcdef"
ASKED = OpenSession(INVITE, voice=True)
SETUP = run.Setup("https://relay.example", "1.2.3", 8123, "token-example", "abi")
WAITED = ("wait", run.SESSION_STOP_S)
CLOSED = [("close",), WAITED]
STOPPED = [("send", "stop"), *CLOSED]


def prepare_with(monkeypatch: pytest.MonkeyPatch, opener: object) -> None:
    monkeypatch.setattr(run, "open_child", opener)
    monkeypatch.setattr(run, "session_children", [])
    monkeypatch.setattr(run, "prepared", None)
    run.prepare(SETUP, lambda: True)


class OpensAsTheAppCloses(Child):
    def __init__(self, argv: list[str], heard: Heard, journal: Journal) -> None:
        run.stop()
        super().__init__(argv, heard, journal)


class Gone(Child):
    def send(self, line: str) -> None:
        raise BrokenPipeError


class Opened(list[Child]):
    def __init__(self, monkeypatch: pytest.MonkeyPatch, kind: type[Child]) -> None:
        super().__init__()
        self.kind = kind
        self.events: list[Event] = []
        self.journal: Journal = []
        prepare_with(monkeypatch, self.open)

    def open(self, argv: list[str], heard: Heard, _: object, timeout: None) -> Child:
        self.journal.append(("open", timeout))
        self.append(self.kind(argv, heard, self.journal))
        return self[-1]

    def start(self) -> Child:
        run.open_session(ASKED, self.events.append)
        return self[-1]

    def close(self) -> None:
        run.close_session(CloseSession(), self.events.append)


def test_with_no_setup_or_not_ready_or_the_app_closing_a_session_is_off_with_no_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch, Child)
    monkeypatch.setattr(run, "prepared", None)
    run.open_session(ASKED, opened.events.append)
    ready = iter((False, True, True))
    run.prepare(SETUP, lambda: next(ready))
    run.open_session(ASKED, opened.events.append)
    assert (opened.events, opened) == ([SessionEnded(ASKED, "off")] * 2, [])
    first = opened.start()
    monkeypatch.setattr(first, "close", run.stop)
    run.open_session(ASKED, opened.events.append)
    assert (opened.events, opened) == ([SessionEnded(ASKED, "off")] * 3, [first])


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
    opened = Opened(monkeypatch, Child)
    for voice in (True, False):
        run.open_session(OpenSession(INVITE, voice), opened.events.append)
        [reopened, (_, first)] = opened.journal[-2:]
        asked = {**SETUP._asdict(), "invite": INVITE, "voice": voice}
        assert (reopened, json.loads(str(first))) == (("open", None), asked)
        assert opened[-1].argv == [sys.executable, "-m", "ritmelli.app", "--session"]
    for on in (True, False):
        run.set_session_voice(SetSessionVoice(on), opened.events.append)
    assert opened.journal[-2:] == [("send", "voice on"), ("send", "voice off")]


def test_each_line_gives_its_event_until_the_end_and_an_unknown_one_logs_no_text(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    opened = Opened(monkeypatch, Child)
    unknown = ("", INVITE, f"linked {INVITE}", f"voice open {INVITE}")
    lines = ("linked", "lost", "voice open", "voice muted", *unknown, "ended stopped")
    for told in ((*lines, "linked", INVITE), ("ended later",), ()):
        child = opened.start()
        for line in (*told, None, None):
            child.heard(line)
    assert opened.events == [
        SessionLinked(ASKED),
        SessionLost(ASKED),
        SessionVoiceChanged(ASKED, None),
        SessionVoiceChanged(ASKED, "muted"),
        SessionEnded(ASKED, "stopped"),
        SessionEnded(ASKED, "failed"),
        SessionEnded(ASKED, "crashed"),
    ]
    assert capsys.readouterr().err == "session: unknown line\n" * len(unknown)


def test_a_child_that_does_not_open_or_is_gone_at_once_ends_the_session_as_crashed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch, Gone)
    opened.start().heard(None)
    opened.close()

    def refused(*_: object) -> None:
        raise PermissionError

    monkeypatch.setattr(run, "open_child", refused)
    with pytest.raises(PermissionError):
        run.open_session(ASKED, opened.events.append)
    assert opened.events == [SessionEnded(ASKED, "crashed")] * 2
    opened.close()


def test_a_close_and_the_next_session_say_stop_the_app_closing_does_not_and_all_end_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch, Child)
    opened.start()
    opened.start()
    opened.close()
    [_, _, *stopped, reopened, _, _, _, _] = opened.journal
    assert (stopped, reopened) == (STOPPED, ("open", None))
    assert opened.journal[-3:] == STOPPED
    for child in opened:
        child.heard("ended host_ended")
        child.heard(None)
    assert opened.events == []
    late = Opened(monkeypatch, OpensAsTheAppCloses)
    late.start()
    assert late.journal[2:] == CLOSED
