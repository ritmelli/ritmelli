from ritmelli.features.library.ops.video_left import video_left
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.kernel import State


def song_of(state: State, track: Track, /) -> str:
    return video_of(state, video_left(state, track.ref), track.video)
