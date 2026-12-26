from ritmelli.kernel import Constant

STREAM_DROPPED = Constant(
    5.0,
    "s",
    why="A stream that stops more than this before its end dropped, as in v0.7.0.",
)


def near_end(seconds: float, duration: float | None, /) -> bool:
    return bool(duration) and seconds >= duration - STREAM_DROPPED
