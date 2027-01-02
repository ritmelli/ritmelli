from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.another_song import another_song
from ritmelli.features.queue.ops.song_failed import song_failed
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolved


@on(Resolved)
def resolved(state: State, event: Resolved, /) -> Outcome[Result]:
    track = state[PlaybackState].track
    if track is not None and another_song(track.ref, event):
        return song_failed(state, "queue.audio_missing")
    return play_stream(state, event)
