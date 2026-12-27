from dataclasses import replace

from ritmelli.features.autoplay.ops.refuse import refuse
from ritmelli.features.autoplay.state import SimilarAsked
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.queue.ops.take import without
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.features.queue.tuning import FAILURES_BEFORE_WAIT
from ritmelli.features.transition.state import (
    NextChanged,
    PassedOver,
    TransitionState,
)
from ritmelli.kernel import Outcome, Result, State


def passed_over(state: State, /) -> Outcome[Result] | None:
    queue, on_air = state[QueueState], positioned(state)
    first, *rest = queue.items
    before = state[TransitionState].passed
    count = 1 + (before.count if before else 0)
    alone = not any(each.similar for each in rest)
    if on_air is None or first.pinned or not first.similar or alone:
        return None
    if count >= FAILURES_BEFORE_WAIT:
        return None
    passed = PassedOver(video_of(state, on_air.ref, on_air.video), count)
    left = refuse(state.put(without(queue, first.qid)), (first,))
    counted = replace(state[TransitionState], passed=passed)
    asked = (SimilarAsked(), NextChanged())
    return Outcome(left.put(counted), events=asked)
