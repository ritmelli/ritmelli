from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.another_song import another_song
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.kernel import Outcome, State, on
from ritmelli.sources.effects import Resolved


@on(Resolved)
def resolved(state: State, event: Resolved, /) -> Outcome[NowPlaying]:
    track = state[PlaybackState].track
    if track is not None and another_song(track.ref, event):
        return play_failed(no_retries(state), "queue.audio_missing")
    return play_stream(state, event)
