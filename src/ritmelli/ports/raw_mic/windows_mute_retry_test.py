from unittest import mock

import pytest

from ritmelli.ports.raw_mic import windows_mute
from ritmelli.ports.raw_mic.tuning import MUTE_SEARCH_S
from ritmelli.ports.raw_mic.windows_mute import WindowsMute
from ritmelli.ports.raw_mic.windows_mute_test import now as now


def test_a_read_that_comes_later_is_found_as_the_wait_ends_and_then_kept(
    now: list[float],
) -> None:
    read = mock.Mock(return_value=False)
    mute_of = mock.Mock(side_effect=[None, read, read])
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
    mute.shut(0)
    held = mute.read_once(held)
    mute.shut(9)
    assert mute.read_once(held) == (9, read)


@pytest.mark.parametrize("stop", [True, False])
def test_a_retry_abandoned_while_checking_the_time_starts_no_search(
    now: list[float], stop: bool
) -> None:
    search = mock.Mock(return_value=None)
    mute = WindowsMute(search)
    mute.shut(7)
    mute.read_once(None)
    assert mute.shut(7) == "unknown_mic"

    def due() -> int:
        if stop:
            mute.closed.set()
        else:
            mute.shut(9)
        return round((now[0] + MUTE_SEARCH_S) * 1e9)

    with mock.patch.object(windows_mute, "perf_counter_ns", due):
        mute.read_once(None)
    assert search.call_args_list == [mock.call(7)]
    if not stop:
        mute.read_once(None)
        assert search.call_args_list[-1] == mock.call(9)
