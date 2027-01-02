import json
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, override
from unittest.mock import MagicMock, call

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.ports.process import child as process
from ritmelli.ports.process.child import Child
from ritmelli.ports.process.child_follow_test import FewThreads
from ritmelli.ports.session import run
from ritmelli.ports.session.effects import (
    CloseSession,
    OpenSession,
    SessionEnded,
    SessionLinked,
    SetSessionVoice,
)
from ritmelli.ports.session.run_child_test import ASKED, DEAF, QUIET, TOKEN, Opened
from ritmelli.ports.session.run_test import INVITE

RELAY = "https://relay.example"
SETUP = run.Setup(relay=RELAY, app="1.2.3", port=8123, remote=TOKEN, abi=r"José\abi")
FIELDS = {
    "relay": str,
    "app": str,
    "port": int,
    "remote": str,
    "abi": str,
    "invite": str,
    "voice": bool,
}
COPIES = """
import sys
for line in sys.stdin:
    print("voice", line.encode().hex(), flush=True)
sys.exit(3 if line == "stop\\n" else 0)
"""
OFF = SessionEnded(ASKED, "off")
CRASHED = SessionEnded(ASKED, "crashed")
pytestmark = pytest.mark.timeout(20)


class Asked(Opened):
    """Sessions that the app asks of the port, each with a child of its own."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.monkeypatch = monkeypatch
        super().__init__(monkeypatch)
        monkeypatch.setattr(run, "session_children", [])
        monkeypatch.setattr(run, "prepared", (SETUP._replace(port=1), bool))
        self.prepare()

    def prepare(self, ready: Callable[[], bool] = lambda: True, **other: str) -> None:
        run.prepare(setup=SETUP._replace(**other), ready=ready)

    @override
    def open(self, argv: list[str], *rest: Any) -> Child:
        assert [child for child in self if child.wait(0) is None] == []
        return super().open(argv, *rest)

    def ask(self, script: str, invite: str = INVITE, voice: bool = True) -> None:
        self.script = script
        asked = OpenSession(invite, voice, lane="session.link")
        run.open_session(asked, lambda event: self.events.put((event, asked)))

    def close(self) -> None:
        run.close_session(CloseSession(), self.events.put)

    def voice(self, on: bool) -> None:
        run.set_session_voice(SetSessionVoice(on), self.events.put)

    def copied(self) -> str:
        return bytes.fromhex(self.heard().blocked).decode()

    def before_the_child_leaves(self, act: Callable[[], None]) -> None:
        """The next close stops at the entry of `SessionChild.leave` until act ends."""
        [session_child] = run.session_children
        leave = session_child.leave

        def act_first(*orders: str) -> bool:
            self.monkeypatch.setattr(session_child, "leave", leave)
            act()
            return leave(*orders)

        self.monkeypatch.setattr(session_child, "leave", act_first)


def test_not_ready_or_with_the_app_closing_a_session_is_off_with_no_child(
    monkeypatch: pytest.MonkeyPatch, recorded: Told, capfd: pytest.CaptureFixture[str]
) -> None:
    opened, ready = Asked(monkeypatch), iter((False, True, False, True))
    opened.prepare(ready=lambda: next(ready))
    for _ in range(4):
        opened.ask(QUIET)
    opened.before_the_child_leaves(run.stop)
    opened.ask(QUIET)
    assert ([opened.heard() for _ in range(3)], len(opened)) == ([OFF] * 3, 2)
    opened.prepare()
    opened.ask(QUIET)
    opened.before_the_child_leaves(lambda: opened.ask(QUIET))
    run.stop()
    assert (opened.heard(), len(opened), opened.events.empty()) == (OFF, 3, True)
    assert (recorded, *capfd.readouterr()) == ([], "", "")


def test_the_child_gets_its_setup_in_the_first_line_and_none_of_it_in_the_argument(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Asked(monkeypatch)
    for invite, voice in ((INVITE, True), ("-Sunday_" * 8, False)):
        opened.ask(COPIES, invite, voice)
        for on in (True, False):
            opened.voice(on)
        given = dict(zip(FIELDS, (*SETUP, invite, voice), strict=True))
        first = json.loads(opened.copied().encode("ascii"))
        assert first == given
        assert {name: type(first[name]) for name in first} == FIELDS
        assert [opened.copied(), opened.copied()] == ["voice on\n", "voice off\n"]
        opened.close()
    argv = [sys.executable, "-m", "ritmelli.app", "--session"]
    assert opened.given == [(argv, None)] * 2
    assert TOKEN not in repr(SETUP)


def test_a_close_and_the_next_session_say_stop_the_app_closing_does_not_and_all_end_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Asked(monkeypatch)

    def close_one_that_is_over() -> None:
        run.session_children[0].heard("ended limit")
        assert opened.heard() == SessionEnded(ASKED, "limit")
        opened.close()
        assert opened[-1].wait(0) == 3

    for leaves in (lambda: None, opened.close, close_one_that_is_over, run.stop):
        opened.ask(COPIES)
        assert opened.copied()
        leaves()
    assert [child.wait(0) for child in opened] == [3, 3, 3, 0]

    def opens_as_the_app_closes(*given: Any) -> Child:
        run.stop()
        opening = opened.open(*given)
        assert opened.heard() == SessionLinked(ASKED)
        return opening

    monkeypatch.setattr(run, "open_child", opens_as_the_app_closes)
    for script in ("print('linked', flush=True)" + COPIES, DEAF):
        opened.prepare()
        opened.ask(script)
    [told, stuck] = opened[-2:]
    assert (told.wait(0), stuck.wait(0) is None, stuck.cause) == (0, False, "late")

    class ClosesFirst(list[run.SessionChild]):
        @override
        def append(self, session_child: run.SessionChild) -> None:
            run.stop()
            super().append(session_child)

    opened.prepare()
    monkeypatch.setattr(run, "open_child", opened.open)
    monkeypatch.setattr(run, "session_children", ClosesFirst())
    opened.ask(COPIES)
    assert opened[-1].wait(0) == 0


def test_a_close_beside_another_returns_only_once_the_child_has_ended_and_is_quiet(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Asked(monkeypatch)
    opened.ask(QUIET)
    [session_child] = run.session_children

    def close_on_the_other_thread() -> None:
        with ThreadPoolExecutor(1) as other_thread:
            other_thread.submit(opened.close).result()
        session_child.heard("linked")
        assert (opened[0].wait(0), opened.events.empty()) == (0, True)

    opened.before_the_child_leaves(close_on_the_other_thread)
    run.stop()
    assert run.session_children == []


def test_a_session_is_refused_until_the_child_of_the_one_before_it_ends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened, before = Asked(monkeypatch), set(threading.enumerate())
    ready = iter((True, True, False, True))
    opened.prepare(ready=lambda: next(ready), abi="a" * 100_000)

    def ends_the_stuck_child_in_time(act: Callable[[], None]) -> None:
        stuck, began = opened[-1], time.monotonic()
        act()
        assert time.monotonic() - began < 3
        assert (stuck.wait(0) is None, stuck.cause) == (False, "late")

    opened.ask(DEAF)
    [stuck] = opened
    assert opened.heard() == SessionLinked(ASKED)
    opened.voice(on=False)
    with monkeypatch.context() as unkillable:
        unkillable.setattr(process, "terminate", kill := MagicMock())
        unkillable.setattr(run, "SESSION_STOP_S", 0.2)
        opened.ask(QUIET)
        opened.ask(QUIET)
        assert [opened.heard(), opened.heard()] == [CRASHED, OFF]
        assert (stuck.wait(0), kill.mock_calls) == (None, [call(stuck.target)] * 2)
    ends_the_stuck_child_in_time(lambda: opened.ask(DEAF))
    assert (opened.heard(), len(opened)) == (SessionLinked(ASKED), 2)
    ends_the_stuck_child_in_time(run.stop)
    while set(threading.enumerate()) - before:
        time.sleep(0.01)
    assert (run.session_children, opened.events.empty()) == ([], True)


def test_a_child_that_does_not_open_or_is_gone_at_once_ends_the_session_as_crashed(
    monkeypatch: pytest.MonkeyPatch, recorded: Told, capfd: pytest.CaptureFixture[str]
) -> None:
    opened = Asked(monkeypatch)
    opened.ask("pass")
    assert opened.heard() == CRASHED
    opened.voice(on=True)
    for most in (1, 2):
        with monkeypatch.context() as few_threads:
            started = FewThreads(few_threads, most)
            with pytest.raises(RuntimeError) as raised:
                opened.ask(QUIET)
        for each in started:
            each.join(5)
        assert (len(started), raised.value is started.refused) == (most, True)
        assert (opened.heard(), opened.events.empty()) == (CRASHED, True)
        assert run.session_children == []
    monkeypatch.setattr(run, "open_child", MagicMock(side_effect=OSError))
    with pytest.raises(OSError, match=r"^$"):
        opened.ask(QUIET)
    opened.voice(on=True)
    assert (opened.heard(), opened.events.empty()) == (CRASHED, True)
    assert (recorded, *capfd.readouterr()) == ([], "", "")
