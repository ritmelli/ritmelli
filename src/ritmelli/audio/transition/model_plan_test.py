from typing import Any, override

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.beat import grid
from ritmelli.audio.beat.downbeat import Downbeat, Times
from ritmelli.audio.beat.downbeat_test import Echo
from ritmelli.audio.core.splice import Splice
from ritmelli.audio.feeder import Kept
from ritmelli.audio.messages import RATE
from ritmelli.audio.transition.beat_plan_test import (
    CLICKS,
    NEXT,
    SECO,
    decoded,
    music,
    tone,
)
from ritmelli.audio.transition.beat_plan_test import no_rubber_band as no_rubber_band
from ritmelli.audio.transition.both_plan_test import CAPACITY, accept
from ritmelli.audio.transition.fade_plan_test import OUT, faded, fewer_samples
from ritmelli.audio.transition.planner import Planned, plan
from ritmelli.audio.transition.planner_test import GENERATION, kept


class Beats(Downbeat):
    def __init__(self, period: float, first: float) -> None:
        super().__init__(Echo(tagged=False))
        self.period, self.first = period, first
        self.heard = list[tuple[int, ...]]()

    @override
    def beats(self, x: NDArray[np.float32], rate: int) -> tuple[Times, Times]:
        self.heard.append(x.shape)
        return np.arange(self.first, len(x) / rate, self.period), np.zeros(0)


HUM = decoded(tone(36.48, 0.1), np.zeros(RATE))
FADED = decoded(faded(tone(48.0, 0.1), 30.5, 1.5))
DROP = 3048
NEXT_94 = decoded(music(60.0, 94.0, 0.43, 0.1, CLICKS))


@pytest.mark.parametrize(
    ("out", "into", "grids"),
    [
        (HUM, NEXT, (100, 0.342, 103, 0.064)),
        (SECO, decoded(tone(40.0, 0.1)), (100, 0.46, 100, 0.062)),
    ],
)
def test_the_model_gives_the_grid_and_the_beat_where_the_onsets_give_none(
    out: Kept, into: Kept, grids: tuple[float, ...]
) -> None:
    planned = plan(
        out, 0.0, into, 0.0, Splice(3600), GENERATION, downbeat=Beats(0.6, 0.1)
    )
    assert isinstance(planned, Planned)
    p = planned.plan
    assert p.grid_out and p.grid_in and p.held > 0
    going, coming = p.grid_out, p.grid_in
    found = (going.bpm, going.phase % going.period, coming.bpm, coming.phase)
    assert found == pytest.approx(grids, abs=0.01)


@pytest.mark.parametrize(("blocks", "reason"), [(1200, None), (1199, "unsteady_end")])
def test_under_a_fade_out_the_model_hears_the_12_s_or_more_before_the_drop(
    blocks: int, reason: str | None
) -> None:
    out = kept(0.0, DROP - blocks, FADED.blocks[DROP - blocks :])
    into = decoded(tone(40.0, 0.1))
    planned = plan(
        out, 0.0, into, 0.0, Splice(3600), GENERATION, downbeat=Beats(0.8, 0.5)
    )
    assert isinstance(planned, Planned)
    assert (planned.plan.beat, planned.plan.reason) == (reason is None, reason)


def test_the_model_places_the_bent_outgoing_beat_when_the_comb_falls_under_3(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scores = iter((2.99, 2.99, 2.99))

    def scored(*args: Any) -> tuple[float, float]:
        return grid.phase(*args)[0], next(scores)

    out, into = fewer_samples(monkeypatch, OUT, NEXT_94)
    monkeypatch.setattr("ritmelli.audio.transition.beat_plan.phase", scored)
    sp, model = Splice(CAPACITY), Beats(0.6 / 0.987, 0.45)
    without = plan(out, 0.0, into, 0.0, sp, GENERATION, bend=accept)
    with_model = plan(out, 0.0, into, 0.0, sp, GENERATION, bend=accept, downbeat=model)
    assert isinstance(without, Planned) and isinstance(with_model, Planned)
    assert (without.plan.beat, without.plan.reason) == (False, "no_phase")
    assert (with_model.plan.beat, with_model.plan.reason) == (True, None)
    assert len(model.heard) == 2
