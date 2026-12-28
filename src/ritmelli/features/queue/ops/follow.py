from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.drop_similar import drop_unpinned
from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def follow(state: State, track: Track, /, similar: bool = False) -> State:
    video, autoplay = video_of(state, track.ref, track.video), state[AutoplayState]
    if not VIDEO_KEY.fullmatch(video):
        return state
    if similar:
        return state.put(replace(autoplay, last_similar=video))
    if state[QueueState].played[-1:] != (video,):
        dropped = drop_unpinned(state, video)
        return dropped.put(
            replace(autoplay, found=(), found_of=video, seed_title=track.title)
        )
    return state
