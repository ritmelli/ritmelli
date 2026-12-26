from dataclasses import replace

from ritmelli.features.playback.ops.find_stream import find_stream
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState, StreamAsked
from ritmelli.kernel import Outcome, Result, State, on


@on(StreamAsked)
def stream_asked(state: State, _event: StreamAsked, /) -> Outcome[Result]:
    queue, loads = state[QueueState], state[PlaybackState].status == "loading"
    waiting = queue.waiting
    if waiting is None or not (waiting.tries and loads and queue.retrying is None):
        return Outcome(state)
    asked = find_stream(waiting.track.ref, "deck.load", waiting.track.similar)
    return Outcome(state.put(replace(queue, retrying=waiting.track.ref)), (asked,))
