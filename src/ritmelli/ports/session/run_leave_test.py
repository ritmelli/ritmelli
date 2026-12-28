import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock, call

import pytest

from ritmelli.kernel import Emit, Event
from ritmelli.ports.process import child as process
from ritmelli.ports.session.effects import SessionLinked
from ritmelli.ports.session.run_child_test import ASKED, DEAF, QUIET, Opened

ORDERS = ["voice on", "voice off", "stop"]
OBEYS = f"import sys; sys.exit(sys.stdin.read().splitlines() != {ORDERS})"
pytestmark = pytest.mark.timeout(20)


def test_orders_come_in_turn_and_then_the_end(monkeypatch: pytest.MonkeyPatch) -> None:
    opened = Opened(monkeypatch)
    assert (opened.start(OBEYS).leave(*ORDERS), opened[0].wait(0)) == (True, 0)
    assert opened.given == [([sys.executable, "-m", "ritmelli.app", "--session"], None)]


def test_a_child_that_never_reads_holds_no_order_and_is_killed_after_the_stop_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch)
    for over in (False, True):
        session_child = opened.start(DEAF)
        deaf = opened[-1]
        for order in ("a" * 100_000, "voice off"):
            session_child.unsent.put(order)
        monkeypatch.setattr(deaf, "close", (closed := threading.Event()).set)
        assert (opened.heard(), deaf.wait(0)) == (SessionLinked(ASKED), None)
        monkeypatch.setattr(session_child, "over", over)
        began = time.monotonic()
        assert session_child.leave("stop") is True
        assert 1.9 < time.monotonic() - began < 3
        assert closed.wait(1) and (deaf.wait(0) is None, deaf.cause) == (False, "late")


def test_a_child_no_kill_ends_is_told_as_alive(monkeypatch: pytest.MonkeyPatch) -> None:
    opened = Opened(monkeypatch)
    session_child = opened.start(DEAF)
    assert opened.heard() == SessionLinked(ASKED)
    with monkeypatch.context() as unkillable:
        unkillable.setattr(process, "terminate", kill := MagicMock())
        began = time.monotonic()
        assert session_child.leave("stop") is False
        assert 3.9 < time.monotonic() - began < 5
        assert (opened[0].wait(0), kill.mock_calls) == (None, [call(opened[0].target)])
    assert (session_child.leave("stop"), opened.events.empty()) == (True, True)


def test_each_of_two_closes_waits_and_is_quiet(monkeypatch: pytest.MonkeyPatch) -> None:
    opened = Opened(monkeypatch)
    session_child = opened.start(DEAF)
    assert opened.heard() == SessionLinked(ASKED)
    session_child.unsent.put("a" * 100_000)
    leave, wait = session_child.leave, opened[0].wait
    with ThreadPoolExecutor(2) as pool:
        closes = [pool.submit(lambda: (leave("stop"), wait(0))) for _ in range(2)]
        while session_child.unsent.qsize() < 4:
            time.sleep(0.01)
        session_child.heard("lost")
    assert [each.result() for each in closes] == [(True, wait(0))] * 2
    assert opened.events.empty()


def test_a_close_waits_for_an_event_on_its_way_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch)
    session_child = opened.start(QUIET)
    closing = threading.Thread(target=session_child.leave)

    def halfway(event: Event, emit: Emit = session_child.emit) -> None:
        closing.start()
        closing.join(1)
        assert (closing.is_alive(), opened[0].wait(0)) == (True, None)
        emit(event)

    monkeypatch.setattr(session_child, "emit", halfway)
    session_child.heard("linked")
    closing.join()
    assert opened.heard() == SessionLinked(ASKED)


def test_an_event_or_a_voice_order_overtaken_by_a_close_ends_quietly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch)
    overtaken = opened.start(QUIET)
    [quits], emitting = opened, overtaken.emitting
    overtaken.child = MagicMock(wraps=quits, wait=lambda _=0: 0)

    def close_first() -> None:
        monkeypatch.setattr(overtaken, "emitting", emitting)
        overtaken.leave("stop")

    monkeypatch.setattr(overtaken, "emitting", lock := MagicMock())
    lock.__enter__.side_effect = close_first
    overtaken.heard("linked")
    assert quits.wait(5) is not None
    overtaken.unsent.put("voice on")
    assert opened.events.empty()
