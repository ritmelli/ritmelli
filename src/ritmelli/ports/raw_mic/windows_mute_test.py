from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from queue import SimpleQueue
from threading import Event, current_thread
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
    held = mute.read_once(None)
    assert mute.shut(7) is None
    for _ in range(2):
        held = mute.read_once(held)
    assert [mute.shut(7), mute.shut(7)] == ["windows_mute", None]
    mute.read_once(held)
    assert [mute.shut(7), mute.shut(7)] == ["windows_mute", "windows_mute"]
    read.side_effect = [True]
    assert mute.read_once(held) == held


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
    held = mute.read_once(None)
    read.side_effect = hangs
    held = mute.read_once(held)
    assert [*seen, mute.shut(7)] == [None, *["windows_mute"] * 3]
    read.side_effect = None
    mute.read_once(held)
    assert mute.shut(7) is None
    now[0] += 1.01 * MUTE_FRESH_S
    assert mute.shut(7) == "windows_mute"
    mute.read_once(held)
    assert mute.shut(7) is None
    now[0] += 0.0701
    assert mute.shut(7) == "windows_mute"


def test_a_read_counts_for_its_microphone_alone_and_one_that_fails_is_a_mute(
    now: list[float], recorded: list[dict[str, Any]]
) -> None:
    read = mock.Mock(side_effect=[False, None, LookupError("it left"), False, False])
    mute_of = mock.Mock(side_effect=[read, None, read, read, read])
    mute = WindowsMute(mute_of)
    assert (mute.read_once(None), mute.shut(0), mute_of.call_count) == (None, None, 0)
    mute.shut(7)
    held = mute.read_once(None)
    assert (mute.shut(7), mute.shut(9)) == (None, "windows_mute")
    told = list[str | None]()
    for _ in range(3):
        held = mute.read_once(held)
        told.append(mute.shut(9))
        now[0] += 1
        assert mute.shut(9) == told[-1]
    assert told == ["unknown_mic", "windows_mute", "windows_mute"]
    for _ in range(2):
        held = mute.read_once(held)
        assert mute.shut(9) is None
    assert mute_of.call_args_list == [mock.call(7), *[mock.call(9)] * 4]
    assert [each["where"] for each in recorded] == ["hear"]
    read.side_effect = [LookupError("it left"), False]
    mute_of.side_effect = [OSError("no answer"), None, read]
    for now[0] in (60.0, 61.0):
        held = mute.read_once(held)
        assert mute.shut(9) == "windows_mute"
    for now[0] in (62.0, 63.0):
        held = mute.read_once(held)
    assert [mute.shut(9), mute.shut(9)] == ["windows_mute", None]
    read.side_effect = lambda: mute.shut(7) is None
    held = mute.read_once(held)
    assert (held, mute.shut(7)) == ((9, read), "windows_mute")
    mute_of.side_effect = (mute.shut(9) or read for _ in range(1))
    assert (mute.read_once(None), mute.shut(9)) == (None, None)
    assert (mute.shut(0), mute.read_once(held)) == (None, None)
    assert [each["where"] for each in recorded] == ["hear"] * 2
    mute.shut(9)
    read.side_effect = ValueError("NULL COM pointer access")
    assert (mute.read_once((9, read)), mute.shut(9)) == (None, "windows_mute")
    assert [each["opens"] for each in recorded] == [True] * 3
    read.side_effect = [False]
    now[0] += 1
    held = mute.read_once((9, read))
    read.side_effect = lambda: mute.shut(7) and 1 / 0
    assert (mute.read_once(held), mute.shut(9)) == (None, "windows_mute")


def test_a_change_during_a_search_that_hangs_leaves_the_old_microphone_unread(
    now: list[float],
) -> None:
    """Each side waits for the other, so a look that waited for a call would hang."""
    begun, ends = SimpleQueue[str](), SimpleQueue[None]()

    def hangs(call: str) -> None:
        begun.put(f"{call} in {current_thread().name}")
        ends.get(timeout=1)

    def mute_of(target: int) -> ReadMute:
        hangs(f"search {target}")
        return lambda: hangs(f"read {target}") is not None

    mute = WindowsMute(mute_of)
    mute.shut(7)
    with ThreadPoolExecutor(1, "turns") as pool:
        pool.submit(lambda: mute.read_once(mute.read_once(None)))
        for call in ("search 7", "search 263", "read 263"):
            assert begun.get(timeout=1) == f"{call} in turns_0"
            assert mute.shut(263) == "windows_mute"
            ends.put(None)
    assert mute.shut(263) is None


def test_a_search_thrown_away_changes_no_look_and_one_that_fails_is_a_mute(
    now: list[float], recorded: list[dict[str, Any]]
) -> None:
    def leaves(_target: int) -> ReadMute | None:
        mute.shut(263)
        return finds()

    read = mock.Mock(return_value=False)
    finds = mock.Mock(side_effect=[OSError("no answer"), None, read])
    for _ in range(3):
        mute_of = mock.Mock(return_value=read)
        mute = WindowsMute(mute_of)
        mute.shut(263)
        mute.read_once(None)
        assert mute.shut(7) == "windows_mute"
        mute_of.side_effect = leaves
        assert (mute.read_once(None), mute.shut(263)) == (None, None)
        mute_of.side_effect = OSError("no answer")
        assert (mute.read_once(None), mute.shut(263)) == (None, "windows_mute")
        mute.shut(7)
        mute_of.side_effect = None
        assert (mute.read_once(None), mute.shut(7)) == ((7, read), None)
    assert [each["where"] for each in recorded] == ["hear"] * 2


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
