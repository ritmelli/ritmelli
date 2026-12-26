import math
import traceback
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

from ritmelli import diagnostics
from ritmelli.audio.beat.downbeat import Downbeat
from ritmelli.audio.core.splice import Splice
from ritmelli.audio.effects import Plan
from ritmelli.audio.feeder import Kept
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.transition.beat_plan import on_beat, on_fade
from ritmelli.audio.transition.choice import choice
from ritmelli.audio.transition.ending import beginning, ending
from ritmelli.audio.transition.handover import handover
from ritmelli.audio.transition.levels import block_at, levels, second
from ritmelli.audio.transition.render import Draft, as_played, render, unstretched
from ritmelli.audio.transition.tuning import HEADROOM_S, RENDER_S

VOLUME = Plan(
    False,
    0.0,
    0.0,
    0.0,
    1.0,
    0.0,
    0.0,
    0.0,
    0.0,
    0.0,
    0.0,
    1.0,
    0.0,
    None,
    None,
    None,
    None,
)


class Planned(NamedTuple):
    at_block: int
    latest_block: int
    in_from_block: int
    in_seconds: float
    in_db: float
    plan: Plan
    file_end: float


def refused(*_: object) -> bool:
    return False


def plan(
    out: Kept,
    out_db: float,
    into: Kept,
    in_db: float,
    splice: Splice,
    generation: int,
    now: Callable[[], float] = lambda: -math.inf,
    bend: Callable[
        [int, Sequence[NDArray[np.float32]], Sequence[float]], bool
    ] = refused,
    downbeat: Downbeat | None = None,
) -> Planned | Plan:
    end = ending(levels(out))
    if end is None:
        return replace(VOLUME, reason="no_end")
    chosen = choice(end)
    starts = np.array([second(out, block) for block in range(len(out.blocks))])
    file_end = second(out, len(out.blocks))
    in_levels = levels(into)
    start = beginning(in_levels)
    entry = block_at(into, start)
    overlap = round(chosen.overlap * RATE / BLOCK)
    if len(into.blocks) <= entry + overlap:
        return replace(VOLUME, reason="short_start")
    try:
        draft = (on_fade if chosen.fade else on_beat)(
            out, into, end, start, starts, in_levels, downbeat, now
        )
    except Exception as error:
        traceback.print_exc()
        diagnostics.fault(error, "planner")
        draft = "failed"
    gains = (10 ** (out_db / 20), 10 ** (in_db / 20))
    headroom = round(HEADROOM_S * RATE / BLOCK)
    while True:
        if not isinstance(draft, Draft):
            ready = now() + RENDER_S
            if chosen.cross < ready + HEADROOM_S:
                headroom = 0
            hand = handover(starts, file_end, max(chosen.cross, min(ready, file_end)))
            fades = dict.fromkeys(("fade_out", "fade_in", "full_at"), chosen.overlap)
            volume = replace(VOLUME, start=start, reason=draft, **fades)
            coming = unstretched(into, entry, overlap, hand.silent_blocks * BLOCK)
            draft = Draft(hand, *coming, overlap * BLOCK, overlap * BLOCK, volume)
        cross = draft.hand.cross
        if cross is None:
            return replace(VOLUME, reason="short_end")
        at_block = render(out, cross, draft, gains, splice, generation)
        if at_block is None:
            return replace(VOLUME, reason="short_start")
        latest = at_block - headroom
        on_time = now() < second(as_played(out, draft.bend), latest - out.first)
        if not draft.plan.beat or (
            on_time and (draft.bend is None or bend(*draft.bend))
        ):
            break
        draft = None
    at = draft.plan.at if draft.plan.beat else cross
    resumed = float(draft.seconds[-1])
    made = replace(draft.plan, at=at, cross=cross)
    return Planned(at_block, latest, draft.from_block, resumed, in_db, made, file_end)
