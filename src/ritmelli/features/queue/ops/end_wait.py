from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def end_wait(state: State, /) -> State:
    queue = state[QueueState]
    if queue.waiting is None:
        return state
    retrying = None if queue.waiting.entry else queue.retrying
    ended = state.put(replace(queue, retrying=retrying, waiting=None))
    match state[PlaybackState].track:
        case Track(similar=True) as track:
            return follow(ended, track, similar=True)
        case _:
            return ended
