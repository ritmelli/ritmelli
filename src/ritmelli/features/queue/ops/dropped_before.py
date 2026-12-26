from ritmelli.features.playback.state import Track
from ritmelli.kernel import Constant

STREAM_DROPPED = Constant(
    5.0,
    "s",
    why="A stream that stops more than this before its end dropped, as in v0.7.0.",
)
STREAM_RETRIES = Constant(
    2.0, "streams", why="As many new streams as v0.7.0 gets for one track."
)


def dropped_before(track: Track, retries: int, /) -> float | None:
    if not track.duration or not track.ref.startswith("youtube:"):
        return None
    if retries >= int(STREAM_RETRIES):
        return None
    return track.duration - STREAM_DROPPED
