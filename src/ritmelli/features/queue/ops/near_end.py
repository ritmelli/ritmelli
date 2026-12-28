from ritmelli.audio.effects import reached_cutoff
from ritmelli.kernel import Constant

STREAM_DROPPED = Constant(
    5.0,
    "s",
    why="A stream that stops more than this before its end dropped, as in v0.7.0.",
)


def cutoff(duration: float, /) -> float:
    return duration - STREAM_DROPPED


def near_end(seconds: float, duration: float | None, /) -> bool:
    return bool(duration) and reached_cutoff(seconds, cutoff(duration))
