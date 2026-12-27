from collections.abc import Callable
from unittest import mock

import pytest

from ritmelli.audio.raw_voice.gate import Gate, RawBlock
from ritmelli.audio.raw_voice.gate_test import OPEN, said
from ritmelli.ports.raw_mic import windows_mute
from ritmelli.ports.raw_mic.tuning import MUTE_FRESH_S
from ritmelli.ports.raw_mic.windows_mute import ReadMute, WindowsMute
from ritmelli.ports.raw_mic.windows_mute_test import now as now


class Interrupted(WindowsMute):
    """One that read no mute at 7, and whose next read alone finds one. It does `then`
    once, right after it stores the attribute `after`."""

    after = ""

    def __init__(self) -> None:
        read = mock.Mock(side_effect=[False, True, False])
        super().__init__(lambda _target: read)
        self.then: Callable[[], object] = dict
        self.shut(7)
        self.held = self.read_once(None)

    def __setattr__(self, name: str, value: object) -> None:
        super().__setattr__(name, value)
        if name == self.after:
            self.after = ""
            self.then()


@pytest.mark.usefixtures("now")
def test_a_mute_shuts_the_look_that_comes_as_it_is_told_and_not_one_more() -> None:
    mute, looks = Interrupted(), list[str | None]()
    mute.after, mute.then = "_last", lambda: looks.append(mute.shut(7))
    mute.read_once(mute.read_once(mute.held))
    assert [*looks, mute.shut(7)] == ["windows_mute", None]


@pytest.mark.usefixtures("now")
def test_a_mute_found_in_the_middle_of_a_look_shuts_one_look_alone() -> None:
    mute = Interrupted()
    mute.after, mute.then = "_seen", lambda: mute.read_once(mute.held)
    looks = [mute.shut(7)]
    mute.read_once(mute.held)
    assert [*looks, mute.shut(7), mute.shut(7)] == [None, "windows_mute", None]


@pytest.mark.usefixtures("now")
def test_a_mute_that_ended_is_not_told_after_a_look_at_another_or_at_none() -> None:
    for other in (0, 9):
        mute = Interrupted()
        mute.read_once(mute.read_once(mute.held))
        mute.shut(other)
        assert mute.shut(7) is None
    mute = Interrupted()
    mute.read_once((7, lambda: mute.shut(263) is not None))
    mute.read_once((263, lambda: False))
    assert [mute.shut(263), mute.shut(263)] == [None, None]
    mute.after, mute.then = "_shuts", lambda: mute.shut(int("263"))
    mute.read_once(mute.read_once(None))
    assert [mute.shut(263), mute.shut(263)] == ["windows_mute", None]


def test_a_slow_search_does_not_make_its_first_answer_old(now: list[float]) -> None:
    def mute_of(_target: int) -> ReadMute:
        now[0] += 2 * MUTE_FRESH_S
        return lambda: False

    mute = WindowsMute(mute_of)
    mute.shut(9)
    mute.read_once(None)
    assert mute.shut(9) is None


def test_a_mute_told_80_ms_late_gives_no_voice(now: list[float]) -> None:
    """Before the mute, of 0 to 19 ms, `said` is negative. The read at 99 ms is slow."""

    def passes(ms: int) -> None:
        for at in range(round(1000 * now[0]) + 1, round(1000 * now[0]) + ms + 1):
            now[0] = at / 1000
            if at % 10 == 0:
                out.extend(gate.take(now[0], OPEN._replace(pcm=said(at)), mute.shut(7)))

    for slow in (0, 48, 500):
        gate, mute, out = Gate(), WindowsMute(mock.Mock()), list[RawBlock]()
        now[0] = -0.721
        for read in (*[bool] * 40, lambda ms=slow: passes(ms) is None, *[bool] * 5):
            mute.read_once((7, passes(20) or read))
        assert {block.pcm[0] < 0 for block in out} == {True}


@pytest.mark.usefixtures("now")
def test_a_turn_reads_only_the_microphone_in_use_as_the_read_begins() -> None:
    def mute_of(target: int) -> ReadMute:
        searches.append(target)
        assert mute.shut(9) == "windows_mute"
        mute.shut(int("263"))
        return read

    searches, read = list[int](), mock.Mock(return_value=False)
    mute = WindowsMute(mute_of)
    mute.shut(263)
    held = mute.read_once(mute.read_once(None))
    assert (held, mute.shut(int("263"))) == ((263, read), None)
    mute.shut(7)
    assert (mute.read_once(held), searches, read.call_count) == (None, [263, 7], 2)
    leaves = mock.MagicMock()
    leaves.__getitem__.side_effect = (mute.shut(9) and x for x in (263, read))
    assert (mute.read_once(leaves), read.call_count) == (None, 2)
    mute.shut(263)
    leaves.__getitem__.side_effect = (mute.shut(9) and x for x in (7,))
    assert (mute.read_once(leaves), searches) == ((263, read), [263, 7, 263])
    with mock.patch.object(
        windows_mute, "perf_counter", side_effect=lambda: mute.shut(9) and 50.0
    ):
        assert (mute.read_once(held), read.call_count) == (None, 3)
    mics = mock.Mock(side_effect=[None, *[mock.Mock(return_value=False)] * 3])
    mute = WindowsMute(mics)
    mute.shut(9)
    held = mute.read_once(None)
    assert (mute.shut(9), mute.shut(7)) == ("unknown_mic", "windows_mute")
    held = mute.read_once(held)
    for reason in ("windows_mute", None, None):
        assert mute.shut(int("2568488199")) == reason
        held = mute.read_once(held)
    assert mics.call_count == 3
