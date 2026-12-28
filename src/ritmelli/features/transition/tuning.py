from ritmelli.kernel import Constant

PREPARE_S = Constant(
    180.0,
    "s",
    why="With 60 s, on a busy PC, the plan came after the outgoing ramp began.",
)
TRY_AGAIN_AFTER = Constant(
    20.0,
    "s",
    why="With 60, a drop of a few seconds in the last minute leaves no time to prepare"
    " the next song. Much less asks again and again while the drop lasts.",
)
BURST_S = Constant(
    1.0, "s", why="Longer waits leave too little time for a mix near the end of a song."
)
