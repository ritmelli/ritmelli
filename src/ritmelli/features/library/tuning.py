from ritmelli.kernel import Constant

COVER_STEP = Constant(
    2.0, "s", why="One cover lookup at a time, so the shelf goes slowly, as in v0.7.0."
)
COVER_RETRY = Constant(
    60.0, "s", why="A failed lookup by name waits this long for the next, as in v0.7.0."
)
CHANNEL_STEP = Constant(
    15.0,
    "s",
    why="A question to YouTube that fails brings no event, so the next one goes by the"
    " clock. The step is longer than a question can take. A song with no channel starts"
    " it again, and it is longer than the wait and the question of the queue for it.",
)
