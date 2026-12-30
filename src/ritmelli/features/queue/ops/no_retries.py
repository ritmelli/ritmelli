from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def no_retries(state: State, /) -> State:
    queue = state[QueueState]
    if queue.retrying is None and queue.waiting is None:
        return state
    return state.put(replace(queue, retrying=None, retries=0, waiting=None))


def ends_internet_wait(state: State, /) -> State:
    queue = state[QueueState]
    if queue.waiting is None:
        return state
    entry, track = queue.waiting.entry, state[PlaybackState].track
    tried = track is None or track.ref != queue.waiting.track.ref
    ended = no_retries(state) if entry else state.put(replace(queue, waiting=None))
    if entry and tried:
        return follow(ended, track_of(state, entry), similar=entry.similar)
    return ended
