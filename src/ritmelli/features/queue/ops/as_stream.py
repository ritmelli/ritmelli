from dataclasses import replace

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.track_video import track_video
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State


def as_stream[T: (Entry, Track)](state: State, each: T, /) -> T | None:
    video = track_video(state, each.ref)
    return None if video is None else replace(each, ref=f"youtube:{video}")
