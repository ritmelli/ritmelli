from dataclasses import replace

from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def no_retries(state: State, /) -> State:
    queue = state[QueueState]
    if queue.retrying is None and queue.waiting is None:
        return state
    return state.put(replace(queue, retrying=None, retries=0, waiting=None))


def end_wait(state: State, /) -> State:
    queue = state[QueueState]
    if queue.waiting is None:
        return state
    entry = queue.waiting.entry
    retrying = None if entry else queue.retrying
    ended = state.put(replace(queue, retrying=retrying, waiting=None))
    if entry and entry.similar:
        return follow(ended, track_of(state, entry), similar=True)
    return ended
