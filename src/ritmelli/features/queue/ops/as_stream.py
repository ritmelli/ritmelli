from dataclasses import replace

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.ops.track_video import download_refs
from ritmelli.features.queue.ops.video_id import LINK_PREFIXES
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State

LINK_REFS = tuple(f"youtube:{prefix}" for prefix in LINK_PREFIXES)


def stream_ref(
    state: State, ref: str, video: str, retained: str | None = None, /
) -> str | None:
    if VIDEO_KEY.fullmatch(video):
        return video
    targets = (*download_refs(state, ref), video, f"youtube:{retained}")
    return next((target for target in targets if target.startswith(LINK_REFS)), None)


def as_stream[T: (Entry, Track)](state: State, each: T, /) -> T | None:
    ref = stream_ref(state, each.ref, video_of(state, each.ref), each.video)
    return replace(each, ref=ref) if ref else None
