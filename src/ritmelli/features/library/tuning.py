from ritmelli.kernel import Constant

COVER_STEP = Constant(
    2.0, "s", why="One cover lookup at a time, so the shelf goes slowly, as in v0.7.0."
)
COVER_RETRY = Constant(
    60.0, "s", why="A lookup that failed waits this long for the next, as in v0.7.0."
)
CHANNEL_STEP = Constant(
    15.0,
    "s",
    why="A question to YouTube that fails tells nobody, so the next one goes by the"
    " clock, and later than the longest a question can take: two are never out at once."
    " A question of the queue, for a song that has no channel, ends within it too.",
)
