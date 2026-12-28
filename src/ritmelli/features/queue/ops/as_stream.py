from dataclasses import replace

from ritmelli.features.library.ops.played import downloaded_id, played
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.retire import VIDEO_KEY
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


def stream_ref(state: State, ref: str, retained: str | None = None, /) -> str | None:
    video = video_of(state, ref)
    if VIDEO_KEY.fullmatch(video):
        return video
    saved = ref.removeprefix("shelf:")
    for job in state[LibraryState].downloads:
        if job.record_id == saved and job.id.startswith(LINK_REFS):
            return job.id
    links = (video, f"youtube:{retained}")
    urls = (link for link in links if link.startswith(LINK_REFS))
    return next((url for url in urls if downloaded_id(state, url) is None), None)


def as_stream[T: (Entry, Track)](state: State, each: T, /) -> T | None:
    ref = stream_ref(state, each.ref, each.video)
    return replace(each, ref=ref) if ref else None
