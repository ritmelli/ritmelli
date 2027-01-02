from dataclasses import replace

from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def without(state: State, gone: set[str], /) -> State:
    queue = state[QueueState]
    items = tuple(item for item in queue.items if item.qid not in gone)
    order = tuple(qid for qid in queue.built_order if qid not in gone)
    return state.put(replace(queue, items=items, built_order=order))
