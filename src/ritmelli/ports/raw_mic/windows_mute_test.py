from threading import Event, current_thread
from time import perf_counter
from typing import Any
from unittest import mock

import pytest

from ritmelli.ports.raw_mic import windows_mute
from ritmelli.ports.raw_mic.tuning import MUTE_FRESH_S, MUTE_HANG_S, MUTE_POLL_S
from ritmelli.ports.raw_mic.windows_mute import WindowsMute


class SlowRead:
    """A read that says there is no mute after `late` s, or once `answered`."""

    def __init__(self, late: float = 3 * MUTE_POLL_S) -> None:
        self.late, self.thread = late, current_thread()
        self.asked, self.answered = Event(), Event()

    def __call__(self) -> bool:
        self.thread = current_thread()
        self.asked.set()
        self.answered.wait(self.late)
        return False

    def closed(self) -> float:
        """The seconds of a close that comes while this read is asked."""
        mute = WindowsMute(lambda _target: self)
        mute.shut(7)
        close = mute.listen()
        assert self.asked.wait(5)
        began = perf_counter()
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
    mute_of = mock.Mock(return_value=read)
    mute = WindowsMute(mute_of)
    assert mute.shut(7) == "windows_mute"
    held = mute.turn(None)
    assert mute.shut(7) is None
    for _ in range(2):
        held = mute.turn(held)
    assert [mute.shut(7), mute.shut(7)] == ["windows_mute", None]
    mute.turn(held)
    assert [mute.shut(7), mute.shut(7)] == ["windows_mute", "windows_mute"]
    assert mute_of.call_args_list == [mock.call(7)]


def test_a_read_that_hangs_shuts_and_its_late_answer_is_already_old(
    now: list[float],
) -> None:
    seen = list[str | None]()

    def hangs() -> bool:
        for now[0] in (MUTE_FRESH_S, 1.01 * MUTE_FRESH_S, 0.5):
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


def test_a_read_counts_for_its_microphone_alone_and_one_that_fails_is_a_mute(
    now: list[float], recorded: list[dict[str, Any]]
) -> None:
    left, gone = LookupError("it left"), OSError("no answer")
    read = mock.Mock(side_effect=[None, left, False, False, left, False])
    searches = [lambda: mute.shut(9) is None, None, read, read, gone, read, None, read]
    mute_of = mock.Mock(side_effect=searches)
    mute = WindowsMute(mute_of)
    assert (mute.turn(None), mute.shut(0), mute_of.call_count) == (None, None, 0)
    mute.shut(7)
    held = mute.turn(None)
    assert (mute.shut(7), mute.shut(9)) == (None, "windows_mute")
    told = list[str | None]()
    for _ in range(4):
        held = mute.turn(held)
        told.append(mute.shut(9))
        now[0] += 1
        assert mute.shut(9) == told[-1]
    assert told == ["unknown_mic", *["windows_mute"] * 3]
    for _ in range(2):
        held = mute.turn(held)
        assert mute.shut(9) is None
    held = mute.turn(held)
    assert mute.shut(9) == "windows_mute"
    held = mute.turn(mute.turn(held))
    assert [mute.shut(9), mute.shut(9)] == ["windows_mute", None]
    assert (mute.shut(0), mute.turn(held)) == (None, None)
    assert mute_of.call_args_list == [mock.call(7), *[mock.call(9)] * 7]
    assert [each["where"] for each in recorded] == ["hear"] * 2


def test_its_thread_keeps_one_read_until_it_is_closed() -> None:
    closed, read = mock.Mock(), mock.Mock(return_value=False)
    closed.wait.side_effect = [False, False, False, True]
    mute_of = mock.Mock(return_value=read)
    mute = WindowsMute(mute_of)
    mute.shut(7)
    mute.keep(closed)
    assert (read.call_count, mute_of.call_count, mute.shut(7)) == (3, 1, None)
    assert closed.wait.call_args_list == [mock.call(MUTE_POLL_S)] * 4
    assert 2 * MUTE_POLL_S <= MUTE_FRESH_S


def test_the_close_waits_for_a_slow_answer_and_the_end_of_its_thread() -> None:
    read = SlowRead()
    read.closed()
    assert not read.thread.is_alive()


def test_the_close_leaves_a_read_that_never_answers() -> None:
    read = SlowRead(9)
    took = read.closed()
    assert 10 * MUTE_POLL_S <= MUTE_HANG_S <= took < 2
    assert (read.thread.is_alive(), read.thread.daemon) == (True, True)
    read.answered.set()
    read.thread.join(5)
    assert not read.thread.is_alive()
