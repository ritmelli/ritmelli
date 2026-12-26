from collections.abc import Sequence
from dataclasses import replace

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.core.deck_test import block
from ritmelli.audio.core.splice import Splice
from ritmelli.audio.effects import Plan
from ritmelli.audio.feeder import Kept
from ritmelli.audio.transition.planner import Planned, plan

GENERATION = 9


def track(*parts: tuple[int, float]) -> list[NDArray[np.float32]]:
    return [one for count, level in parts for one in [block(level)] * count]


def kept(seconds: float, first: int, blocks: Sequence[NDArray[np.float32]]) -> Kept:
    return Kept(1, seconds, first, blocks, True, None)


def played(splice: Splice) -> tuple[NDArray[np.float32], list[float]]:
    assert splice.start(GENERATION)
    taken: list[NDArray[np.float32]] = []
    seconds: list[float] = []
    while (audio := splice.take()) is not None:
        taken.append(audio[:, 0])
        seconds.append(splice.seconds)
    return np.concatenate(taken), seconds


def going(splice: Splice) -> NDArray[np.float32]:
    assert splice.start(GENERATION)
    parts: list[NDArray[np.float32]] = []
    while splice.take() is not None:
        parts.append(splice.outgoing[:, 0])
    return np.concatenate(parts)


def volume(at: float, start: float, overlap: float) -> Plan:
    return Plan(
        False,
        at,
        start,
        at,
        1.0,
        0.0,
        0.0,
        0.0,
        overlap,
        overlap,
        0.0,
        1.0,
        overlap,
        None,
        None,
        None,
        None,
    )


def hard(at: float, start: float, reason: str) -> Plan:
    return replace(volume(at, start, 0.25), reason=reason)


B = kept(0.0, 0, track((50, 0.0), (2000, 0.25)))
HARD = kept(30.0, 6000, [*track((1000, 0.5)), block(0.5)[:240]])
FADE = kept(0.0, 3000, [*track((6000, 0.5), (1000, 0.125)), block(0.125)[:240]])


def test_a_hard_ending_crosses_on_the_end_of_its_sound_into_the_sound_of_b() -> None:
    splice = Splice(25)
    planned = plan(HARD, 0.0, B, 0.0, splice, GENERATION)
    assert planned == Planned(
        6975, 6945, 75, 0.75, 0.0, hard(99.75, 0.5, "short_end"), 100.01
    )
    audio, _ = played(splice)
    expected = [0.5, 0.53033, 0.25007]
    assert audio[[0, 6000, 11999]].tolist() == pytest.approx(expected, abs=1e-5)


def test_a_fade_out_crosses_along_its_fall_for_8_s_at_most() -> None:
    splice = Splice(800)
    planned = plan(FADE, 0.0, B, 0.0, splice, GENERATION)
    fade = replace(volume(92.0, 0.5, 8.0), reason="unsteady_end")
    assert planned == Planned(9200, 9170, 850, 8.5, 0.0, fade, 100.01)


def test_the_splice_plays_b_up_to_the_block_its_deck_goes_on_from() -> None:
    steps = kept(0.0, 0, [*track((10, 0.0)), *(block(n / 100) for n in range(1, 99))])
    splice = Splice(25)
    planned = plan(HARD, -1000.0, steps, 0.0, splice, GENERATION)
    assert planned == Planned(
        6975, 6945, 35, 0.35, 0.0, hard(99.75, 0.1, "short_end"), 100.01
    )
    audio, seconds = played(splice)
    assert audio[-480:] == pytest.approx(steps.blocks[34][:, 0], rel=3e-3)
    assert seconds == pytest.approx([n / 100 for n in range(11, 36)])


def test_the_level_gain_of_a_and_of_b_comes_in_the_splice() -> None:
    splice = Splice(25)
    planned = plan(HARD, -6.0, kept(0.0, 0, track((26, 0.25))), 3.0, splice, GENERATION)
    assert planned == Planned(
        6975, 6945, 25, 0.25, 3.0, hard(99.75, 0.0, "short_end"), 100.01
    )
    audio, _ = played(splice)
    expected = [0.25059, 0.4269, 0.35317]
    assert audio[[0, 6000, 11999]].tolist() == pytest.approx(expected, abs=1e-5)
    outgoing = going(splice)[[0, 6000, 11999]].tolist()
    assert outgoing == pytest.approx([0.25059, 0.1772, 0.00003], abs=1e-5)
    assert splice.gains.tolist() == [10 ** (-6 / 20), 10 ** (3 / 20)]


@pytest.mark.parametrize(
    ("out", "reason"),
    [
        (kept(0.0, 0, [block(0.5), *track((9000, 0.0))]), "no_end"),
        (kept(0.0, 9950, [*track((49, 0.5)), block(0.5)[:240]]), "short_end"),
    ],
)
def test_no_sound_in_the_last_90_s_or_a_handover_inside_the_headroom_is_refused(
    out: Kept, reason: str
) -> None:
    refused = replace(volume(0.0, 0.0, 0.0), reason=reason)
    assert plan(out, 0.0, B, 0.0, Splice(25), GENERATION) == refused
