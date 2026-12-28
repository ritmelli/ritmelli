from dataclasses import replace

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def take(state: State, qid: str, /) -> tuple[State, Track] | None:
    queue = state[QueueState]
    picked = [item for item in queue.items if item.qid == qid]
    if not picked:
        return None
    entry = picked[0]
    items = tuple(item for item in queue.items if item.qid != qid)
    order = tuple(each for each in queue.built_order if each != qid)
    left = replace(queue, items=items, built_order=order)
    return state.put(left), track_of(state, entry)
