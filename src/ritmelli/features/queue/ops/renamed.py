from collections.abc import Mapping

from ritmelli.features.library.state import Record
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.change_copies import change_copies
from ritmelli.features.queue.ops.from_youtube import other_video
from ritmelli.features.queue.ops.video_of import ref_by_video, video_of
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State


def renamed(state: State, record: Record, /) -> State:
    ref = f"shelf:{record.id}"
    same = {ref, video_of(state, ref)}

    def names(each: Entry | Track) -> Mapping[str, object]:
        if ref_by_video(each.ref, each.video) not in same:
            return {}
        names: dict[str, object] = {"title": record.title}
        if not record.from_youtube:
            names |= {"video": other_video(each.ref, each.video), "from_youtube": False}
        if isinstance(each, Track):
            return names
        return {
            **names,
            "album_title": record.album_title,
            "album_artist": record.album_artist,
        }

    return change_copies(state, names)
