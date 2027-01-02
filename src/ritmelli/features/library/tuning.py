from ritmelli.kernel import Constant

UNDO = Constant(
    60.0,
    "s",
    why="The file of a deleted record waits this long, for the record to come back with"
    " it. Longer, it takes the room on the disk that the delete was to free.",
)
COVER_STEP = Constant(
    2.0, "s", why="One cover lookup at a time, so the shelf goes slowly, as in v0.7.0."
)
COVER_RETRY = Constant(
    60.0, "s", why="A failed lookup by name waits this long for the next, as in v0.7.0."
)
