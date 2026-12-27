from collections.abc import Callable
from unittest import mock

from ritmelli.audio.raw_voice.gate import Blocked
from ritmelli.ports.raw_mic.tuning import MUTE_SEARCH_S
from ritmelli.ports.raw_mic.windows_mute import ReadMute, WindowsMute
from ritmelli.ports.raw_mic.windows_mute_test import now as now


def ran(
    now: list[float], mute_of: Callable[[int], ReadMute | None], uses: list[int]
) -> tuple[list[tuple[int, int]], list[Blocked | None]]:
    """The turn and the microphone of each search, and what each look says. Before each
    turn comes a look at the next of `uses`. The wait of the thread moves the clock."""
    searches, looks = list[tuple[int, int]](), list[Blocked | None]()

    def search(target: int) -> ReadMute | None:
        searches.append((len(looks), target))
        return mute_of(target)

    def wait(span: float) -> bool:
        now[0] += span
        looks.append(mute.shut(uses[len(looks)]))
        return len(looks) == len(uses)

    mute = WindowsMute(search)
    with mock.patch.object(mute.closed, "wait", wait):
        mute.keep()
    return searches, looks


def test_a_microphone_with_no_read_is_searched_for_four_times_in_a_second(
    now: list[float],
) -> None:
    def slow(_target: int) -> None:
        now[0] += 2 * MUTE_SEARCH_S

    for mute_of, reason in (
        (mock.Mock(return_value=None), "unknown_mic"),
        (slow, "unknown_mic"),
        (mock.Mock(side_effect=OSError("no answer")), "windows_mute"),
        (mock.Mock(return_value=mock.Mock(return_value=None)), "windows_mute"),
    ):
        searches, looks = ran(now, mute_of, [9] * 51)
        assert searches == [(turn, 9) for turn in (1, 14, 27, 40)]
        assert looks == ["windows_mute", *[reason] * 50]


def test_a_change_of_microphone_does_not_wait_and_starts_a_wait_of_its_own(
    now: list[float],
) -> None:
    uses = [*[9] * 5, *[7] * 20, *[9] * 4, 0, 0, *[9] * 20]
    searches, looks = ran(now, lambda _target: None, uses)
    assert searches == [(1, 9), (6, 7), (19, 7), (26, 9), (39, 9)]
    reasons = ["unknown_mic" if use else None for use in uses]
    reasons[0] = reasons[5] = reasons[25] = "windows_mute"
    assert looks == reasons


def test_a_read_that_comes_later_is_found_as_the_wait_ends_and_then_kept(
    now: list[float],
) -> None:
    read = mock.Mock(return_value=False)
    mute_of = mock.Mock(side_effect=[None, read, read])
    mute = WindowsMute(mute_of)
    mute.shut(9)
    held = mute.read_once(None)
    assert mute.shut(9) == "unknown_mic"
    now[0] += 0.99 * MUTE_SEARCH_S
    held = mute.read_once(held)
    assert (held, mute_of.call_count) == (None, 1)
    now[0] = 50.0 + MUTE_SEARCH_S
    for reads in (1, 2, 3):
        held = mute.read_once(held)
        assert (mute.shut(9), mute_of.call_count) == (None, 2)
        assert read.call_count == reads
    mute.shut(0)
    held = mute.read_once(held)
    mute.shut(9)
    assert mute.read_once(held) == (9, read)
