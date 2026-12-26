from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def waits_for_similar(state: State, /) -> bool:
    """Whether the first similar track that comes plays at once: the last track ended
    with an empty queue, or a skip stopped it there."""
    return state[PlaybackState].status == "ended" or state[QueueState].stopped_empty


def ends_wait(state: State, /) -> State:
    queue = state[QueueState]
    if not queue.stopped_empty:
        return state
    return state.put(replace(queue, stopped_empty=False))
