import re
from dataclasses import replace

from ritmelli.audio.effects import ReadPosition
from ritmelli.features.library.ops.played import played as record_for
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.deleted import deleted
from ritmelli.features.queue.ops.video_id import LINK_REFS
from ritmelli.features.queue.ops.video_of import ref_by_video, video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Constant, State

HISTORY = Constant(50, "tracks", why="As many tracks back as v0.7.0 keeps.")
PLAYED = Constant(2000, "videos", why="As many videos played as v0.7.0 keeps.")
VIDEO_KEY = re.compile(r"youtube:[A-Za-z0-9_-]{11}")


def played_with(played: tuple[str, ...], video: str, /) -> tuple[str, ...]:
    if VIDEO_KEY.fullmatch(video) and played[-1:] != (video,):
        return (*played, video)[-int(PLAYED) :]
    return played


def for_replay(state: State, track: Track, /) -> Track:
    ref = ref_by_video(track.ref, track.video)
    if track.ref.startswith(LINK_REFS) and (record := record_for(state, ref)):
        link = track.ref.removeprefix("youtube:")
        return replace(track, ref=f"shelf:{record.id}", video=link)
    return track


def retire(state: State, /) -> tuple[State, tuple[ReadPosition, ...]]:
    queue, track = state[QueueState], state[PlaybackState].track
    if track is None or deleted(state, track.ref):
        return state, ()
    ref = ref_by_video(track.ref, track.video)
    read = (ReadPosition(f"save:{ref}"),) if positioned(state) else ()
    history = (*queue.history, for_replay(state, track))[-int(HISTORY) :]
    played = played_with(queue.played, video_of(state, track.ref, track.video))
    return state.put(replace(queue, history=history, played=played)), read
