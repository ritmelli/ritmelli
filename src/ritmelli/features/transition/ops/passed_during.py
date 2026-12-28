from ritmelli.features.library.ops.video_left import video_left
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.transition.state import PassedOver, TransitionState
from ritmelli.kernel import State


def song_on_air(state: State, track: Track, /) -> str:
    ref = video_left(state, track.ref)
    passed = state[TransitionState].passed
    if passed and not track.video and ref != track.ref and track == positioned(state):
        return passed.song
    return video_of(state, ref, track.video)


def passed_during(
    state: State, track: Track | None, moved: bool, /
) -> PassedOver | None:
    passed = state[TransitionState].passed
    if track is None or passed is None:
        return passed
    song = song_on_air(state, track)
    return None if moved and song != passed.song else PassedOver(song, passed.count)
