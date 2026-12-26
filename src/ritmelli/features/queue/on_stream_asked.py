from dataclasses import replace

from ritmelli.features.playback.ops.find_stream import find_stream
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState, StreamAsked
from ritmelli.kernel import Outcome, Result, State, on


@on(StreamAsked)
def stream_asked(state: State, _event: StreamAsked, /) -> Outcome[Result]:
    queue, deck = state[QueueState], state[PlaybackState]
    waits = queue.waiting and queue.waiting.tries and queue.retrying is None
    if deck.track is None or deck.status != "loading" or not waits:
        return Outcome(state)
    asked = find_stream(deck.track.ref, "deck.load", deck.track.similar)
    return Outcome(state.put(replace(queue, retrying=deck.track.ref)), (asked,))
