from threading import Event
from typing import Any
from unittest import mock

import pytest

from ritmelli.ports.raw_mic import windows_mute
from ritmelli.ports.raw_mic.tuning import MUTE_FRESH_S, MUTE_POLL_S
from ritmelli.ports.raw_mic.windows_mute import WindowsMute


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


def test_a_read_that_hangs_shuts_and_its_late_answer_is_already_old(
    now: list[float],
) -> None:
    seen = list[str | None]()

    def hangs() -> bool:
        for now[0] in (0.1, 0.11, 0.5):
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


def test_its_thread_keeps_one_read_until_it_is_closed() -> None:
    closed, turns = Event(), list[bool]()

    def read() -> bool:
        turns.append(False)
        if len(turns) == 3:
            closed.set()
        return False

    mute_of = mock.Mock(return_value=read)
    mute = WindowsMute(mute_of)
    mute.shut(7)
    mute.keep(closed)
    assert (len(turns), mute_of.call_count, mute.shut(7)) == (3, 1, None)
    assert 2 * MUTE_POLL_S <= MUTE_FRESH_S
