from dataclasses import replace

from ritmelli.features.playback.ops.find_stream import find_stream
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import QueueState, StreamAsked, Waiting
from ritmelli.kernel import Outcome, Result, State, on


@on(StreamAsked)
def stream_asked(state: State, _event: StreamAsked, /) -> Outcome[Result]:
    match state[QueueState], state[PlaybackState]:
        case (
            QueueState(retrying=None, waiting=Waiting(tries=tries)) as queue,
            PlaybackState(track=Track(ref, similar=similar), status="loading"),
        ) if tries:
            asked = find_stream(ref, "deck.load", similar)
            return Outcome(state.put(replace(queue, retrying=ref)), effects=(asked,))
        case _:
            return Outcome(state)
