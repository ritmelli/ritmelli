from dataclasses import replace

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.from_youtube import from_youtube
from ritmelli.features.queue.ops.video_id import VIDEO, video_id
from ritmelli.features.queue.state import Entry
from ritmelli.sources.effects import Resolved
from ritmelli.storage.effects import AudioFound


def filled[T: (Entry, Track)](track: T, found: Resolved | AudioFound, /) -> T:
    if isinstance(found, AudioFound):
        return track
    untitled = f"youtube:{video_id(track.title) or track.title}" == track.ref
    named = video_id(track.ref.removeprefix("youtube:"))
    given = found.id if named is None and VIDEO.fullmatch(found.id or "") else None
    answered = found.of.ref == track.ref == f"youtube:{found.id}"
    return replace(
        track,
        title=found.title if untitled and found.title else track.title,
        channel=track.channel or found.channel,
        duration=track.duration or found.duration,
        thumb=track.thumb or found.thumb,
        video=given or track.video,
        from_youtube=track.from_youtube or (answered and from_youtube(track.ref)),
    )
