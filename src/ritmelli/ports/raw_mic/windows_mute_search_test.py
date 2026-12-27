from collections.abc import Callable
from unittest import mock

from ritmelli.audio.raw_voice.gate import Blocked
from ritmelli.ports.raw_mic.windows_mute import ReadMute, TargetRead, WindowsMute
from ritmelli.ports.raw_mic.windows_mute_order_test import Interrupted
from ritmelli.ports.raw_mic.windows_mute_test import now as now


def ran(
    now: list[float], mute_of: Callable[[int], ReadMute | None], uses: list[int]
) -> tuple[list[tuple[int, int]], list[Blocked | None]]:
    """The turn and the microphone of each search, and what each look says. Before each
    turn comes a look at the next of `uses`. Floats hold 1/64 s exactly, so a turn comes
    as the wait ends."""
    searches, looks = list[tuple[int, int]](), list[Blocked | None]()

    def search(target: int) -> ReadMute | None:
        searches.append((len(looks), target))
        return mute_of(target)

    mute, held = WindowsMute(search), None
    for use in uses:
        now[0] += 1 / 64
        looks.append(mute.shut(int(str(use))))
        held = mute.read_once(held)
    return searches, looks


def test_a_microphone_with_no_read_is_searched_for_four_times_in_a_second(
    now: list[float],
) -> None:
    for mute_of, reason in (
        (mock.Mock(return_value=None), "unknown_mic"),
        (mock.Mock(side_effect=OSError("no answer")), "windows_mute"),
        (mock.Mock(return_value=mock.Mock(return_value=None)), "windows_mute"),
        (mock.Mock(return_value=mock.Mock(side_effect=LookupError)), "windows_mute"),
    ):
        searches, looks = ran(now, mute_of, [263] * 64)
        assert searches == [(turn, 263) for turn in (1, 17, 33, 49)]
        assert looks == ["windows_mute", *[reason] * 63]


def test_a_change_of_microphone_does_not_wait_and_starts_a_wait_of_its_own(
    now: list[float],
) -> None:
    def silent() -> bool | None:
        mute.shut(7)
        mute.shut(263)

    uses = [*[263] * 5, *[7] * 20, *[263] * 4, 0, 0, *[263] * 20]
    searches, looks = ran(now, lambda _target: None, uses)
    assert searches == [(1, 263), (6, 7), (22, 7), (26, 263), (42, 263)]
    reasons = ["unknown_mic" if use else None for use in uses]
    reasons[0] = reasons[5] = reasons[25] = "windows_mute"
    assert looks == reasons
    for back in (7, 263):
        mute_of = mock.Mock(side_effect=[None, silent, None])
        mute = WindowsMute(mute_of)
        mute.shut(263)
        mute.read_once(None)
        assert (mute.shut(7), mute.shut(263)) == ("windows_mute", "unknown_mic")
        mute.read_once(None)
        mute.shut(back)
        mute.read_once(None)
        assert mute_of.mock_calls == [mock.call(mic) for mic in (263, 263, back)]
    look, found = Interrupted(), list[TargetRead | None]()
    look.read_once((7, lambda: None))
    look.after, look.then = "_target", lambda: found.append(look.read_once(None))
    look.shut(263)
    assert [each and each[0] for each in found] == [263]


def test_a_read_found_by_a_slow_search_as_the_wait_ends_is_new_and_then_kept(
    now: list[float],
) -> None:
    def slow(_target: int) -> ReadMute | None:
        now[0] += 0.125
        return next(finds)

    read = mock.Mock(return_value=False)
    finds = iter([None, read, read])
    searches, looks = ran(now, slow, [*[9] * 20, 0, *[9] * 3])
    assert searches == [(1, 9), (17, 9), (22, 9)]
    assert looks == ["windows_mute", *["unknown_mic"] * 16, *[None] * 7]
    assert read.call_count == 7
    mute = WindowsMute(mock.Mock(side_effect=[None, read]))
    mute.shut(9)
    held = mute.read_once(None)
    assert mute.shut(9) == "unknown_mic"
    for _ in range(2):
        now[0] += 0.125
        held = mute.read_once(held)
    assert (held, mute.shut(9)) == ((9, read), None)
