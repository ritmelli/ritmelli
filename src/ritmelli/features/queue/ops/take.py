from dataclasses import replace

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State


def take_entry(state: State, qid: str, /) -> tuple[State, Entry] | None:
    queue = state[QueueState]
    picked = [item for item in queue.items if item.qid == qid]
    if not picked:
        return None
    entry = picked[0]
    items = tuple(item for item in queue.items if item.qid != qid)
    order = tuple(each for each in queue.built_order if each != qid)
    left = replace(queue, items=items, built_order=order)
    return state.put(left), entry


def take(state: State, qid: str, /) -> tuple[State, Track] | None:
    taken = take_entry(state, qid)
    if taken is None:
        return None
    left, entry = taken
    return left, track_of(state, entry)
