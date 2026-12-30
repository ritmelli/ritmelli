from dataclasses import replace

from ritmelli.features.playback.ops.find_stream import find_stream
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.as_stream import as_stream
from ritmelli.features.queue.ops.link_of import link_of
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.kernel import Outcome, State, on
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import AudioMissing


@on(AudioMissing)
def audio_missing(state: State, _event: AudioMissing, /) -> Outcome[NowPlaying]:
    match state[PlaybackState]:
        case PlaybackState(track=Track() as track) as deck if streamed := as_stream(
            state, track
        ):
            found = find_stream(streamed.ref, "deck.load", streamed.similar)
            return Outcome(state.put(replace(deck, track=streamed)), reply_on=found)
        case PlaybackState(track=Track(ref)) if link := link_of(state, ref):
            return Outcome(state, reply_on=Resolve(link, lane="deck.load"))
        case _:
            return play_failed(state, "queue.audio_missing")
