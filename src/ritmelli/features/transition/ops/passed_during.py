from ritmelli.features.library.ops.video_left import video_left
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.transition.state import PassedOver, TransitionState
from ritmelli.kernel import State


def song_on_air(state: State, track: Track, /) -> str:
    ref = video_left(state, track.ref)
    if track.video or VIDEO_KEY.fullmatch(ref):
        return video_of(state, ref, track.video)
    return video_of(state, track.ref)


def passed_during(state: State, now: Track | None, moved: bool, /) -> PassedOver | None:
    passed = state[TransitionState].passed
    if now is None or passed is None:
        return passed
    song = song_on_air(state, now)
    return None if moved and song != passed.song else PassedOver(song, passed.count)
