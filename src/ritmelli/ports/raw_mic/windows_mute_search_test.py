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
        looks.append(mute.shut(int(str(uses[len(looks)]))))
        return len(looks) == len(uses)

    mute = WindowsMute(search)
    with mock.patch.object(mute.closed, "wait", wait):
        mute.keep()
    return searches, looks


def test_the_wait_before_a_new_search_starts_when_the_failed_attempt_ends(
    now: list[float],
) -> None:
    def slow(_target: int) -> None:
        now[0] += 2 * MUTE_SEARCH_S

    for mute_of, reason in (
        (mock.Mock(return_value=None), "unknown_mic"),
        (slow, "unknown_mic"),
        (mock.Mock(side_effect=OSError("no answer")), "windows_mute"),
        (mock.Mock(return_value=mock.Mock(return_value=None)), "windows_mute"),
        (mock.Mock(return_value=mock.Mock(side_effect=LookupError)), "windows_mute"),
    ):
        searches, looks = ran(now, mute_of, [263] * 51)
        assert searches == [(turn, 263) for turn in (1, 14, 27, 40)]
        assert looks == ["windows_mute", *[reason] * 50]


def test_a_change_of_microphone_does_not_wait_and_starts_a_wait_of_its_own(
    now: list[float],
) -> None:
    uses = [*[263] * 5, *[7] * 20, *[263] * 4, 0, 0, *[263] * 20]
    searches, looks = ran(now, lambda _target: None, uses)
    assert searches == [(1, 263), (6, 7), (19, 7), (26, 263), (39, 263)]
    reasons = ["unknown_mic" if use else None for use in uses]
    reasons[0] = reasons[5] = reasons[25] = "windows_mute"
    assert looks == reasons
