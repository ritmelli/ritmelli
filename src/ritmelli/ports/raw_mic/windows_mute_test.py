import sys
from concurrent.futures import ThreadPoolExecutor
from queue import SimpleQueue
from threading import Thread, current_thread
from typing import Any
from unittest import mock

import pytest

from ritmelli.audio.ring import target_of
from ritmelli.ports.raw_mic import windows_mute
from ritmelli.ports.raw_mic.tuning import MUTE_FRESH_S
from ritmelli.ports.raw_mic.windows_mute import ReadMute, WindowsMute
from ritmelli.ports.win_volume.mic_mute_test import NOWHERE
from ritmelli.ports.win_volume.run import MicMute


@pytest.fixture
def now(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    clock = [50.0]
    monkeypatch.setattr(windows_mute, "perf_counter_ns", lambda: round(clock[0] * 1e9))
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
    now[0] = 86_400.0
    mute.read_once(held)
    now[0] += 0.07
    assert mute.shut(7) is None
    now[0] += 1e-9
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
    for _ in range(2):
        held = mute.read_once(held)
        assert mute.shut(9) == "windows_mute"
        now[0] += 1
    held = mute.read_once(held)
    now[0] += 1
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


def test_a_change_during_a_search_that_hangs_leaves_the_old_microphone_unread(
    now: list[float],
) -> None:
    """Each side waits for the other, so a look that waited for a call would hang."""
    begun, ends = SimpleQueue[str](), SimpleQueue[None]()

    def hangs(call: str) -> None:
        begun.put(call if current_thread() is worker else "")
        ends.get(timeout=1)

    def mute_of(target: int) -> ReadMute:
        hangs(f"search {target}")
        return lambda: hangs(f"read {target}") is not None

    mute = WindowsMute(mute_of)
    mute.shut(7)
    with ThreadPoolExecutor(1) as pool:
        worker = pool.submit(current_thread).result()
        pool.submit(lambda: mute.read_once(mute.read_once(None)))
        for call in ("search 7", "search 263", "read 263"):
            assert begun.get(timeout=1) == call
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
    mute_of = mock.Mock(return_value=read)
    mute = WindowsMute(mute_of)
    mute.shut(263)
    mute.read_once(None)
    mute_of.side_effect = leaves
    for _ in range(3):
        assert mute.shut(7) == "windows_mute"
        assert (mute.read_once(None), mute.shut(263)) == (None, None)
    mute_of.side_effect = None
    for target in (7, 263):
        mute.shut(target)
        assert mute.read_once(None) == (target, read)
        assert mute.shut(target) is None
    mute_of.side_effect = OSError("no answer")
    assert (mute.read_once(None), mute.shut(263)) == (None, "windows_mute")
    assert [each["where"] for each in recorded] == ["hear"] * 2
    mute = WindowsMute(lambda _target: read)
    mute.shut(9)
    read.side_effect = [False]
    held = mute.read_once((9, read))
    read.side_effect = lambda: mute.shut(7) and 1 / 0
    assert (mute.read_once(held), mute.shut(9)) == (None, "windows_mute")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Core Audio")
def test_windows_has_no_reader_for_a_missing_microphone() -> None:
    target = target_of(NOWHERE)
    calls = SimpleQueue[tuple[int, Thread]]()

    def lookup(chosen: int) -> ReadMute | None:
        calls.put((chosen, current_thread()))
        return MicMute().of(chosen)

    mute = WindowsMute(lookup)
    mute.shut(target)
    close = mute.listen()
    try:
        chosen, worker = calls.get(timeout=5)
        assert chosen == target
        assert calls.get(timeout=5) == (target, worker)
        assert mute.shut(target) == "unknown_mic"
    finally:
        close()
    assert not worker.is_alive()
