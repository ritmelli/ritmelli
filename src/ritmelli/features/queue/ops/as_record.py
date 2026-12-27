from dataclasses import replace

from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.filled import filled
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State


def as_record[T: (Entry, Track)](state: State, each: T, /) -> T:
    if each.ref.startswith("shelf:"):
        return each
    library, video = state[LibraryState], video_of(state, each.ref, each.video)
    brought = {job.record_id for job in library.downloads if job.id == each.ref}
    for record in library.shelf:
        saved = f"youtube:{record.youtube_id}"
        by_link = record.id in brought and VIDEO_KEY.fullmatch(saved)
        if saved == video or by_link:
            tempo = each.tempo or record.tempo
            return replace(filled(each, record), ref=f"shelf:{record.id}", tempo=tempo)
    return each
