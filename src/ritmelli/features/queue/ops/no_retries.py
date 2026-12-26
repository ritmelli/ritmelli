from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def no_retries(state: State, /) -> State:
    queue = state[QueueState]
    if queue.retrying is None and queue.waiting is None:
        return state
    return state.put(replace(queue, retrying=None, retries=0, waiting=None))


def end_wait(state: State, /) -> State:
    queue, track = state[QueueState], state[PlaybackState].track
    if queue.waiting is None:
        return state
    retrying = None if queue.waiting.entry else queue.retrying
    ended = state.put(replace(queue, retrying=retrying, waiting=None))
    return follow(ended, track, similar=True) if track and track.similar else ended
