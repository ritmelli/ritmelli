from typing import Any

import pytest

from ritmelli.audio.core.splice import Splice
from ritmelli.audio.transition.beat_plan_test import no_rubber_band as no_rubber_band
from ritmelli.audio.transition.fade_plan_test import INTRO, OUT
from ritmelli.audio.transition.planner import Planned, plan
from ritmelli.audio.transition.planner_test import GENERATION, HARD, B, hard
from ritmelli.audio.transition.render import render
from ritmelli.audio.transition.tuning import HEADROOM_S, RENDER_S


def test_a_beat_plan_that_raises_crosses_by_volume_and_says_it_failed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def raises(*_: object) -> str:
        raise ArithmeticError("the beat plan fell")

    monkeypatch.setattr("ritmelli.audio.transition.planner.on_beat", raises)
    planned = plan(HARD, 0.0, B, 0.0, Splice(25), GENERATION)
    assert planned == Planned(
        6975, 6945, 75, 0.75, 0.0, hard(99.75, 0.5, "failed"), 100.01
    )
    assert "ArithmeticError: the beat plan fell" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("rendered_at", "at_block", "latest"),
    [
        (32.97, 4046, 4016),
        (40.46 - RENDER_S - HEADROOM_S, 4046, 4016),
        (40.2, 4046, 4046),
        (47.9, 4800, 4800),
    ],
)
def test_a_beat_plan_whose_headroom_ends_in_its_render_is_answered_by_volume(
    monkeypatch: pytest.MonkeyPatch, rendered_at: float, at_block: int, latest: int
) -> None:
    clock = [32.9]

    def slow(*args: Any) -> int | None:
        clock[0] = rendered_at
        return render(*args)

    monkeypatch.setattr("ritmelli.audio.transition.planner.render", slow)
    out = OUT._replace(first=1000)
    planned = plan(out, 0.0, INTRO, 0.0, Splice(3600), GENERATION, lambda: clock[0])
    assert isinstance(planned, Planned)
    p = planned.plan
    at = at_block / 100
    assert (planned.at_block, p.beat, p.at, p.reason) == (at_block, False, at, None)
    assert planned.latest_block == latest
