from dataclasses import replace

from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.retire import within_limits
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def no_retries(state: State, /) -> State:
    queue = state[QueueState]
    if queue.retrying is None and queue.waiting is None:
        return state
    left = within_limits(queue)
    return state.put(replace(left, retrying=None, retries=0, waiting=None))


def ends_internet_wait(state: State, /) -> State:
    queue = state[QueueState]
    if queue.waiting is None:
        return state
    entry, cut = queue.waiting.entry, queue.waiting.track
    if entry is None:
        return state.put(replace(within_limits(queue), waiting=None))
    ended = no_retries(state)
    if entry.similar or entry.ref != cut.ref:
        return follow(ended, track_of(state, entry), similar=entry.similar)
    return ended
