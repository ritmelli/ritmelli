from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.link_of import link_of
from ritmelli.features.queue.ops.song_failed import song_failed
from ritmelli.features.queue.ops.stream_instead import stream_instead
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import AudioMissing


@on(AudioMissing)
def audio_missing(state: State, _event: AudioMissing, /) -> Outcome[Result]:
    track = state[PlaybackState].track
    if track and (link := link_of(state, track.ref)):
        return Outcome(state, reply_on=Resolve(link, lane="deck.load"))
    return stream_instead(state) or song_failed(state, "queue.audio_missing")
