from ritmelli.kernel import Constant

COVER_STEP = Constant(
    2.0, "s", why="One cover lookup at a time, so the shelf goes slowly, as in v0.7.0."
)
COVER_RETRY = Constant(
    60.0, "s", why="A lookup that failed waits this long for the next, as in v0.7.0."
)
KEPT_AFTER_DELETE = Constant(
    60.0,
    "s",
    why="A deleted record can come back, whole and with its file, for this long. The"
    " notice shows Undo for 5 s, and the page of a phone or of a hidden tab can be late"
    " to take it away. Longer, the file only takes disk. v0.7.0 deleted it at once.",
)
