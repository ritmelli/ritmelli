from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.track_video import track_video
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State


def track_of(state: State, entry: Entry, /) -> Track:
    video = entry.video or track_video(state, entry.ref)
    if entry.ref == f"youtube:{entry.title}":
        video = entry.title
    return Track(
        entry.ref,
        entry.title,
        entry.duration,
        entry.channel,
        entry.thumb,
        entry.tempo,
        video,
        entry.similar,
        entry.seed_title,
        entry.from_youtube,
    )
