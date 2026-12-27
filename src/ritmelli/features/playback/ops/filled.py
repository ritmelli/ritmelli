from dataclasses import replace

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.from_youtube import youtube_answered
from ritmelli.features.queue.ops.video_id import VIDEO, video_id
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State
from ritmelli.sources.effects import Resolved
from ritmelli.storage.effects import AudioFound


def filled[T: (Entry, Track)](
    state: State, track: T, found: Resolved | AudioFound, /
) -> T:
    if isinstance(found, AudioFound):
        return track
    untitled = f"youtube:{video_id(track.title) or track.title}" == track.ref
    named = video_id(track.ref.removeprefix("youtube:"))
    given = found.id if named is None and VIDEO.fullmatch(found.id or "") else None
    return replace(
        track,
        title=found.title if untitled and found.title else track.title,
        channel=track.channel or found.channel,
        duration=track.duration or found.duration,
        thumb=track.thumb or found.thumb,
        video=given or track.video,
        from_youtube=track.from_youtube or youtube_answered(state, track.ref, found.id),
    )
