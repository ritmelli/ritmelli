from collections.abc import Callable
from threading import Event, Thread, current_thread
from time import perf_counter
from typing import Any
from unittest import mock

import pytest

from ritmelli.ports.raw_mic import windows_mute
from ritmelli.ports.raw_mic.tuning import MUTE_FRESH_S, MUTE_HANG_S, MUTE_POLL_S
from ritmelli.ports.raw_mic.windows_mute import ReadMute, WindowsMute


class SlowRead:
    """A read that says there is no mute after `late` s, or once `answered`."""

    look = 7

    def __init__(self, late: float = 3 * MUTE_POLL_S) -> None:
        self.late, self.thread = late, current_thread()
        self.asked, self.answered = Event(), Event()

    def __call__(self) -> bool:
        self.thread = current_thread()
        self.asked.set()
        self.answered.wait(self.late)
        return False

    def closed(self, mute_of: Callable[[int], ReadMute | None]) -> float:
        """The seconds of a close that comes while this read is asked."""
        mute = WindowsMute(mute_of)
        mute.shut(7)
        close = mute.listen()
        assert self.asked.wait(5)
        began = perf_counter()
        mute.shut(self.look)
        close()
        return perf_counter() - began


@pytest.fixture
def now(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    clock = [50.0]
    monkeypatch.setattr(windows_mute, "perf_counter", lambda: clock[0])
    return clock


def test_a_mute_shuts_while_it_lasts_and_once_when_a_single_read_saw_it(
    now: list[float],
) -> None:
    read = mock.Mock(side_effect=[False, True, False, True])
    mute = WindowsMute(lambda _target: read)
    assert mute.shut(7) == "windows_mute"
    held = mute.turn(None)
    assert mute.shut(7) is None
    for _ in range(2):
        held = mute.turn(held)
    assert [mute.shut(7), mute.shut(7)] == ["windows_mute", None]
    mute.turn(held)
    assert [mute.shut(7), mute.shut(7)] == ["windows_mute", "windows_mute"]
    read.side_effect = [True]
    assert mute.turn(held) == held


def test_a_read_that_hangs_shuts_and_its_late_answer_is_already_old(
    now: list[float],
) -> None:
    seen = list[str | None]()

    def hangs() -> bool:
        for now[0] in (0.07, 0.08, 0.5):
            seen.append(mute.shut(7))
        return False

    read = mock.Mock(return_value=False)
    mute = WindowsMute(lambda _target: read)
    now[0] = 0.0
    mute.shut(7)
    held = mute.turn(None)
    read.side_effect = hangs
    held = mute.turn(held)
    assert [*seen, mute.shut(7)] == [None, *["windows_mute"] * 3]
    read.side_effect = None
    mute.turn(held)
    assert mute.shut(7) is None
    now[0] += 1.01 * MUTE_FRESH_S
    assert mute.shut(7) == "windows_mute"
    mute.turn(held)
    assert mute.shut(7) is None
    now[0] += 0.0701
    assert mute.shut(7) == "windows_mute"


def test_a_read_counts_for_its_microphone_alone_and_one_that_fails_is_a_mute(
    now: list[float], recorded: list[dict[str, Any]]
) -> None:
    read = mock.Mock(side_effect=[False, None, LookupError("it left"), False, False])
    mute_of = mock.Mock(side_effect=[read, None, read, read, read])
    mute = WindowsMute(mute_of)
    assert (mute.turn(None), mute.shut(0), mute_of.call_count) == (None, None, 0)
    mute.shut(7)
    held = mute.turn(None)
    assert (mute.shut(7), mute.shut(9)) == (None, "windows_mute")
    told = list[str | None]()
    for _ in range(3):
        held = mute.turn(held)
        told.append(mute.shut(9))
        now[0] += 1
        assert mute.shut(9) == told[-1]
    assert told == ["unknown_mic", "windows_mute", "windows_mute"]
    for _ in range(2):
        held = mute.turn(held)
        assert mute.shut(9) is None
    assert mute_of.call_args_list == [mock.call(7), *[mock.call(9)] * 4]
    assert [each["where"] for each in recorded] == ["hear"]
    read.side_effect = [LookupError("it left"), False]
    mute_of.side_effect = [OSError("no answer"), None, read]
    for _ in range(2):
        held = mute.turn(held)
        assert mute.shut(9) == "windows_mute"
        now[0] += 1
    held = mute.turn(held)
    now[0] += 1
    held = mute.turn(held)
    assert [mute.shut(9), mute.shut(9)] == ["windows_mute", None]
    read.side_effect = lambda: mute.shut(7) is None
    held = mute.turn(held)
    assert (held, mute.shut(7)) == ((9, read), "windows_mute")
    mute_of.side_effect = (mute.shut(9) or read for _ in range(1))
    assert (mute.turn(None), mute.shut(9)) == ((7, read), "windows_mute")
    assert (mute.shut(0), mute.turn(held)) == (None, None)
    assert [each["where"] for each in recorded] == ["hear"] * 2
    mute.shut(9)
    read.side_effect = ValueError("NULL COM pointer access")
    assert (mute.turn((9, read)), mute.shut(9)) == (None, "windows_mute")
    assert [each["opens"] for each in recorded] == [True] * 3


def test_its_thread_keeps_one_read_until_it_is_closed(now: list[float]) -> None:
    closed, turns = Event(), list[bool]()
    threads = list[Thread]()

    def read() -> bool:
        turns.append(False)
        threads.append(current_thread())
        if len(turns) == 3:
            closed.set()
        return False

    mute_of = mock.Mock(return_value=read)
    mute = WindowsMute(mute_of)
    mute.shut(7)
    mute.keep(closed)
    assert (len(turns), mute_of.call_count, mute.shut(7)) == (3, 1, None)
    assert 2 * MUTE_POLL_S <= MUTE_FRESH_S
    assert round(MUTE_POLL_S + 0.05, 6) <= MUTE_FRESH_S
    waits = mock.Mock(side_effect=[False, False, False, True])
    mute.keep(mock.Mock(wait=waits))
    assert (len(turns), waits.mock_calls) == (6, [mock.call(MUTE_POLL_S)] * 4)
    mute = WindowsMute(lambda _target: threads.append(current_thread()) or read)
    mute.shut(7)
    waits.side_effect = [False, True]
    mute.keep(mock.Mock(wait=waits))
    assert threads == [current_thread()] * 8
    mics = mock.Mock(side_effect=[None, *[mock.Mock(return_value=False)] * 3])
    mute = WindowsMute(mics)
    mute.shut(9)
    held = mute.turn(None)
    assert (mute.shut(9), mute.shut(7)) == ("unknown_mic", "windows_mute")
    held = mute.turn(held)
    for reason in ("windows_mute", None, None):
        assert mute.shut(int("2568488199")) == reason
        held = mute.turn(held)
    assert mics.call_count == 3


def test_the_close_waits_for_a_slow_answer_and_the_end_of_its_thread() -> None:
    lookup, read = SlowRead(), SlowRead()
    lookup.closed(lambda _target: lookup() or mock.Mock(return_value=False))
    assert not lookup.thread.is_alive()
    read.closed(lambda _target: read)
    assert not read.thread.is_alive()
    gone = SlowRead()
    gone.look = 0
    took = gone.closed(lambda _target: gone)
    assert (took < MUTE_HANG_S, gone.thread.is_alive()) == (True, False)


def test_the_close_leaves_a_read_that_never_answers() -> None:
    read = SlowRead(9)
    took = read.closed(lambda _target: read)
    assert 10 * MUTE_POLL_S <= 0.5 <= MUTE_HANG_S <= took < 2
    assert (read.thread.is_alive(), read.thread.daemon) == (True, True)
    read.answered.set()
    read.thread.join(5)
    assert not read.thread.is_alive()
