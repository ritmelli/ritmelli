from dataclasses import replace

from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def _end_trial(queue: QueueState, /) -> QueueState:
    return replace(
        queue, history=tuple(queue.history), played=tuple(queue.played), waiting=None
    )


def no_retries(state: State, /) -> State:
    queue = state[QueueState]
    if queue.retrying is None and queue.waiting is None:
        return state
    return state.put(replace(_end_trial(queue), retrying=None, retries=0))


def ends_internet_wait(state: State, /) -> State:
    queue = state[QueueState]
    if queue.waiting is None:
        return state
    entry = queue.waiting.entry
    ended = no_retries(state) if entry else state.put(_end_trial(queue))
    if entry and entry.similar:
        return follow(ended, track_of(state, entry), similar=True)
    return ended
