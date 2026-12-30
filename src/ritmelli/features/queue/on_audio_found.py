from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.queue.ops.keep_trying import LOOKUP, play_found
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.storage.effects import AudioFound


@on(AudioFound)
def audio_found(state: State, event: AudioFound, /) -> Outcome[Result]:
    if event.of.lane == LOOKUP:
        return play_found(state, f"shelf:{event.of.record}")
    return play_stream(state, event)
