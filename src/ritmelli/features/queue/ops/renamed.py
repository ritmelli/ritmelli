from collections.abc import Mapping

from ritmelli.features.library.state import Record
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.change_copies import change_copies
from ritmelli.features.queue.ops.track_video import record_refs
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State


def renamed(state: State, record: Record, /) -> State:
    same = record_refs(state, f"shelf:{record.id}")

    def names(each: Entry | Track) -> Mapping[str, object]:
        if ref_by_video(each.ref, each.video) not in same:
            return {}
        if isinstance(each, Track):
            return {"title": record.title}
        return {
            "title": record.title,
            "album_title": record.album_title,
            "album_artist": record.album_artist,
        }

    return change_copies(state, names)
