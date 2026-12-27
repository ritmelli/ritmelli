from dataclasses import replace

from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.retire import limit_history
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def no_retries(state: State, /) -> State:
    queue = state[QueueState]
    if queue.retrying is None and queue.waiting is None:
        return state
    return state.put(
        replace(limit_history(queue), retrying=None, retries=0, waiting=None)
    )


def ends_internet_wait(state: State, /) -> State:
    queue = state[QueueState]
    if queue.waiting is None:
        return state
    entry = queue.waiting.entry
    ended = (
        no_retries(state)
        if entry
        else state.put(replace(limit_history(queue), waiting=None))
    )
    if entry and entry.similar:
        return follow(ended, track_of(state, entry), similar=True)
    return ended
