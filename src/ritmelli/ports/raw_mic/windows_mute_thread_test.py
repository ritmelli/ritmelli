from collections.abc import Callable
from threading import Event, Thread, current_thread
from time import perf_counter
from typing import Any
from unittest import mock

from ritmelli.ports.raw_mic import windows_mute
from ritmelli.ports.raw_mic.tuning import (
    MUTE_FRESH_S,
    MUTE_HANG_S,
    MUTE_POLL_S,
    MUTE_SEARCH_S,
)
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


def test_its_thread_keeps_one_read_until_it_is_closed(now: list[float]) -> None:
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
    assert (threads, mute_of.call_count) == ([current_thread()] * 3, 1)
    assert mute.shut(7) is None
    assert round(MUTE_POLL_S + 0.05, 6) <= MUTE_FRESH_S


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


def test_a_search_that_outlives_the_close_starts_no_read(
    now: list[float], recorded: list[dict[str, Any]]
) -> None:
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

    def closes(_target: int) -> ReadMute | None:
        mute.closed.set()
        return finds()

    finds = mock.Mock(side_effect=[OSError("no answer"), None])
    for _ in range(2):
        mute = WindowsMute(closes)
        mute.shut(7)
        mute.read_once((7, bool))
        assert (mute.read_once(None), mute.shut(7)) == (None, None)
    assert [each["where"] for each in recorded] == ["hear"]
    mute = WindowsMute(lambda _target: read)
    mute.shut(7)
    ends = mock.Mock(side_effect=lambda: mute.closed.set() or 0)
    with mock.patch.object(windows_mute, "perf_counter_ns", ends):
        assert mute.read_once((7, read)) is None
    read.assert_not_called()


def test_a_read_that_comes_later_is_found_as_the_wait_ends_and_then_kept(
    now: list[float],
) -> None:
    read = mock.Mock(return_value=False)
    mute_of = mock.Mock(side_effect=[None, read])
    mute = WindowsMute(mute_of)
    mute.shut(9)
    held = mute.read_once(None)
    assert mute.shut(9) == "unknown_mic"
    due = now[0] + MUTE_SEARCH_S
    now[0] += 0.99 * MUTE_SEARCH_S
    assert (mute.shut(7), mute.shut(9)) == ("windows_mute", "unknown_mic")
    held = mute.read_once(held)
    assert (held, mute_of.call_count) == (None, 1)
    now[0] = due
    for reads in (1, 2, 3):
        held = mute.read_once(held)
        assert (mute.shut(9), mute_of.call_count) == (None, 2)
        assert read.call_count == reads
