from dataclasses import replace

from ritmelli.features.library.state import Record
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.video_id import VIDEO, video_id
from ritmelli.features.queue.state import Entry
from ritmelli.sources.effects import Resolved
from ritmelli.storage.effects import AudioFound


def untitled(track: Entry | Track, /) -> bool:
    return f"youtube:{video_id(track.title) or track.title}" == track.ref


def filled[T: (Entry, Track)](track: T, found: Resolved | AudioFound | Record, /) -> T:
    if isinstance(found, AudioFound):
        return track
    named = video_id(track.ref.removeprefix("youtube:"))
    given = found.id if named is None and VIDEO.fullmatch(found.id or "") else None
    return replace(
        track,
        title=found.title if untitled(track) and found.title else track.title,
        channel=track.channel or found.channel,
        duration=track.duration or found.duration,
        thumb=track.thumb or found.thumb,
        video=given or track.video,
    )
