from datetime import timedelta

from ritmelli.kernel import Constant

COVER_STEP = Constant(
    2.0, "s", why="One cover lookup at a time, so the shelf goes slowly, as in v0.7.0."
)
COVER_RETRY = Constant(
    60.0, "s", why="A failed lookup by name waits this long for the next, as in v0.7.0."
)
KEPT_AFTER_DELETE = Constant(
    timedelta(minutes=1).total_seconds(),
    "s",
    why="Allow for a phone or hidden tab that shows Undo late.",
)
