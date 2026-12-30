from dataclasses import replace

from ritmelli.features.autoplay.ops.refuse import refuse
from ritmelli.features.autoplay.state import SimilarAsked
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.song_of import song_of
from ritmelli.features.transition.state import PassedOver, TransitionState
from ritmelli.features.transition.tuning import MOST_PASSED
from ritmelli.kernel import Outcome, Result, State


def gave_place(state: State, /) -> Outcome[Result] | None:
    transition, queue = state[TransitionState], state[QueueState]
    on_air, passed = positioned(state), transition.passed
    count = passed.count if passed else 0
    head, *behind = queue.items
    chosen = head.pinned or not head.similar
    last = not any(each.similar for each in behind)
    if on_air is None or chosen or last or count >= MOST_PASSED:
        return None
    order = tuple(qid for qid in queue.built_order if qid != head.qid)
    left = state.put(replace(queue, items=tuple(behind), built_order=order))
    counted = PassedOver(song_of(state, on_air), count + 1)
    found = find_next(refuse(left, (head,)).put(replace(transition, passed=counted)))
    return replace(found, events=(SimilarAsked(),))
