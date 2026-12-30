from collections.abc import Callable
from threading import Event, Thread, current_thread
from time import perf_counter
from unittest import mock

import pytest

from ritmelli.ports.raw_mic import windows_mute
from ritmelli.ports.raw_mic.tuning import MUTE_FRESH_S, MUTE_HANG_S, MUTE_POLL_S
from ritmelli.ports.raw_mic.windows_mute import ReadMute, WindowsMute
from ritmelli.ports.raw_mic.windows_mute_test import now as now


class SlowRead:
    """A read that says there is no mute after `late` s, or once `answered`."""

    look = 7

    def __init__(self, late: float = 3 * MUTE_POLL_S) -> None:
        self.late = late
        self.thread: Thread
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


def test_its_thread_keeps_one_read_until_it_is_closed(
    now: list[float], monkeypatch: pytest.MonkeyPatch
) -> None:
    threads = list[Thread]()

    def read() -> bool:
        threads.append(current_thread())
        if len(threads) == 3:
            mute.closed.set()
        return False

    mute_of = mock.Mock(return_value=read)
    mute = WindowsMute(mute_of)
    mute.shut(7)
    mute.keep()
    assert (len(threads), mute_of.call_count, mute.shut(7)) == (3, 1, None)
    assert round(MUTE_POLL_S + 0.05, 6) <= MUTE_FRESH_S
    mute.closed.clear()
    waits = mock.Mock(side_effect=[False, False, False, True])
    monkeypatch.setattr(mute.closed, "wait", waits)
    mute.keep()
    assert (len(threads), waits.mock_calls) == (6, [mock.call(MUTE_POLL_S)] * 4)
    mute = WindowsMute(lambda _target: threads.append(current_thread()) or read)
    mute.shut(7)
    waits.side_effect = [False, True]
    monkeypatch.setattr(mute.closed, "wait", waits)
    mute.keep()
    assert threads == [current_thread()] * 8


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
    assert 0.5 <= MUTE_HANG_S <= took < 2
    assert 2 * MUTE_HANG_S <= 2
    assert (read.thread.is_alive(), read.thread.daemon) == (True, True)
    read.answered.set()
    read.thread.join(5)
    assert not read.thread.is_alive()


def test_the_close_gives_its_thread_no_more_than_the_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    thread = mock.Mock()
    monkeypatch.setattr(windows_mute, "Thread", thread)
    close = WindowsMute(mock.Mock()).listen()
    close()
    assert thread.return_value.join.mock_calls == [mock.call(MUTE_HANG_S)]


def test_a_search_that_outlives_the_close_starts_no_read(now: list[float]) -> None:
    lookup = SlowRead(9)
    read = mock.Mock(return_value=False)
    mute = WindowsMute(lambda _target: lookup() or read)
    mute.shut(7)
    close = mute.listen()
    assert lookup.asked.wait(5)
    close()
    mute.shut(7)
    assert lookup.thread.is_alive()
    lookup.answered.set()
    lookup.thread.join(5)
    assert (lookup.thread.is_alive(), mute.shut(7)) == (False, "windows_mute")

    def fails(_target: int) -> None:
        mute.closed.set()
        raise OSError("no answer")

    mute = WindowsMute(fails)
    mute.shut(7)
    held = mute.read_once((7, bool))
    mute.shut(0)
    held = mute.read_once(held)
    mute.shut(7)
    assert (mute.read_once(held), mute.shut(7)) == (None, None)
    mute = WindowsMute(lambda _target: read)
    mute.shut(7)
    ends = mock.Mock(side_effect=lambda: mute.closed.set() or 0)
    with mock.patch.object(windows_mute, "perf_counter_ns", ends):
        assert mute.read_once((7, read)) is None
    read.assert_not_called()


def test_a_switch_during_lookup_reaches_the_new_reader() -> None:
    lookup = SlowRead(9)
    old, switched = mock.Mock(return_value=False), Event()

    def find(target: int) -> ReadMute:
        if target == 7:
            lookup()
            return old
        assert target == 9
        return lambda: switched.set() is not None

    mute = WindowsMute(find)
    mute.shut(7)
    close = mute.listen()
    try:
        assert lookup.asked.wait(3)
        mute.shut(9)
        lookup.answered.set()
        assert switched.wait(3)
    finally:
        lookup.answered.set()
        close()
    old.assert_not_called()
