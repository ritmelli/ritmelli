import re
from dataclasses import replace

from ritmelli.audio.effects import ReadPosition
from ritmelli.features.library.ops.played import played as record_for
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.deleted import deleted
from ritmelli.features.queue.ops.video_id import LINK_REFS
from ritmelli.features.queue.ops.video_of import ref_by_video, video_of
from ritmelli.features.queue.state import QueueState, Waiting
from ritmelli.kernel import Constant, State

HISTORY = Constant(50, "tracks", why="As many tracks back as v0.7.0 keeps.")
PLAYED = Constant(2000, "videos", why="As many videos played as v0.7.0 keeps.")
VIDEO_KEY = re.compile(r"youtube:[A-Za-z0-9_-]{11}")


class Replay(Waiting):
    """Keep the outgoing track until its link identifies the next recording."""


def outgoing(state: State, /) -> Track | None:
    held = state[QueueState].waiting
    return held.track if isinstance(held, Replay) else state[PlaybackState].track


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


def retire(state: State, keep: bool = False) -> tuple[State, tuple[ReadPosition, ...]]:
    queue, track = state[QueueState], outgoing(state)
    if track is None or deleted(state, track.ref):
        return state, ()
    ref = ref_by_video(track.ref, track.video)
    read = (ReadPosition(f"save:{ref}"),) if positioned(state) else ()
    if keep:
        return state, read
    history = (*queue.history, for_replay(state, track))[-int(HISTORY) :]
    played = played_with(queue.played, video_of(state, track.ref, track.video))
    return state.put(replace(queue, history=history, played=played)), read
