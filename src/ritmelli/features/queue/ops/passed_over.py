from dataclasses import replace

from ritmelli.features.autoplay.ops.refuse import refuse
from ritmelli.features.autoplay.state import SimilarAsked
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.queue.state import QueueState
from ritmelli.features.queue.tuning import FAILURES_BEFORE_WAIT
from ritmelli.features.transition.ops.passed_during import song_on_air
from ritmelli.features.transition.state import NextChanged, PassedOver, TransitionState
from ritmelli.kernel import Outcome, Result, State


def passed_over(state: State, /) -> Outcome[Result] | None:
    queue, on_air = state[QueueState], positioned(state)
    first, *rest = queue.items
    before = state[TransitionState].passed
    count = 1 + (before.count if before else 0)
    if on_air is None or first.pinned or not first.similar:
        return None
    if count >= FAILURES_BEFORE_WAIT or not any(each.similar for each in rest):
        return None
    passed = PassedOver(song_on_air(state, on_air), count)
    order = tuple(qid for qid in queue.built_order if qid != first.qid)
    left = state.put(replace(queue, items=tuple(rest), built_order=order))
    counted = replace(state[TransitionState], passed=passed)
    skipped = refuse(left.put(counted), (first,))
    return Outcome(skipped, events=(SimilarAsked(), NextChanged()))
