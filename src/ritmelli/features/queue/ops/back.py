from dataclasses import replace

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.as_record import as_record
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def back(state: State, /) -> tuple[State, Track] | None:
    queue = state[QueueState]
    if not queue.history:
        return None
    *history, last = queue.history
    left = state.put(replace(queue, history=tuple(history)))
    return left, as_record(state, last)
