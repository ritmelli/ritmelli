from dataclasses import replace

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.transition.state import PassedOver, TransitionState
from ritmelli.kernel import State


def passed_during(
    state: State, track: Track | None, moved: bool, /
) -> PassedOver | None:
    passed = state[TransitionState].passed
    if track is None or passed is None:
        return passed
    song = video_of(state, track.ref, track.video)
    other = moved and song != passed.song
    return None if other else replace(passed, song=song)
