from dataclasses import replace

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.ops.track_video import track_video
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State


def as_stream[T: (Entry, Track)](state: State, each: T, /) -> T | None:
    ref = video_of(state, each.ref)
    if not VIDEO_KEY.fullmatch(ref):
        link = track_video(state, each.ref)
        if not link or not link.startswith(("http://", "https://")):
            return None
        ref = f"youtube:{link}"
    return replace(each, ref=ref)
