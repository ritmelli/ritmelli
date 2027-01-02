from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.from_youtube import from_youtube
from ritmelli.features.queue.ops.track_video import track_video
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State


def track_of(state: State, entry: Entry, /) -> Track:
    unsure = from_youtube(entry.ref) and not entry.from_youtube
    video = entry.video if unsure else entry.video or track_video(state, entry.ref)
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
