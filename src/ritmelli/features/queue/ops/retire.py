import re
from dataclasses import replace

from ritmelli.audio.effects import ReadPosition
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.deleted import deleted
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Constant, State

HISTORY = Constant(50, "tracks", why="As many tracks back as v0.7.0 keeps.")
PLAYED = Constant(2000, "videos", why="As many videos played as v0.7.0 keeps.")
VIDEO_KEY = re.compile(r"youtube:[A-Za-z0-9_-]{11}")


class BeforeStart(str):
    """The last video before a song played, even if that song has no video."""


def played_with(played: tuple[str, ...], video: str, /) -> tuple[str, ...]:
    if VIDEO_KEY.fullmatch(video) and played[-1:] != (video,):
        return (*played, video)[-int(PLAYED) :]
    return played


def retire(state: State, /) -> tuple[State, tuple[ReadPosition, ...]]:
    queue, track = state[QueueState], state[PlaybackState].track
    if track is None:
        return state, ()
    if not state[PlaybackState].starting and queue.played:
        played = (*queue.played[:-1], BeforeStart(queue.played[-1]))
        queue = replace(queue, played=played)
        state = state.put(queue)
    if deleted(state, track.ref):
        return state, ()
    history = (*queue.history, track)[-int(HISTORY) :]
    played = played_with(queue.played, video_of(state, track.ref, track.video))
    read = (ReadPosition(f"save:{track.ref}"),) if positioned(state) else ()
    return state.put(replace(queue, history=history, played=played)), read
