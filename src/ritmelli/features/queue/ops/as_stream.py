from dataclasses import replace

from ritmelli.features.library.ops.played import downloaded_id, played
from ritmelli.features.library.state import Record
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.ops.track_video import download_refs
from ritmelli.features.queue.ops.video_id import LINK_PREFIXES, LINK_REFS
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State
from ritmelli.sources.effects import Resolved


def recording(state: State, ref: str, found: Resolved, /) -> Record | None:
    record = played(state, ref)
    if record is None or downloaded_id(state, found.of.ref) not in (None, record.id):
        return None
    known = record.youtube_id
    if known and not known.startswith(LINK_PREFIXES) and found.id not in (None, known):
        return None
    return record


def stream_ref(
    state: State, ref: str, video: str, retained: str | None = None, /
) -> str | None:
    if VIDEO_KEY.fullmatch(video):
        return video
    targets = (*download_refs(state, ref), video, f"youtube:{retained}")
    owners = (None, ref.removeprefix("shelf:"))
    links = (target for target in targets if target.startswith(LINK_REFS))
    return next((link for link in links if downloaded_id(state, link) in owners), None)


def as_stream[T: (Entry, Track)](state: State, each: T, /) -> T | None:
    ref = stream_ref(state, each.ref, video_of(state, each.ref), each.video)
    return replace(each, ref=ref) if ref else None
