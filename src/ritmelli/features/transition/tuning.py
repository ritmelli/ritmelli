from ritmelli.kernel import Constant

PREPARE_S = Constant(
    180.0,
    "s",
    why="With 60 s, on a busy PC, the plan came after the outgoing ramp began.",
)
TRY_AGAIN_AFTER = Constant(
    20.0,
    "s",
    why="A song whose lookup failed is looked up at most 9 times in the 180 s before the"
    " end of the one on air. With 60, a drop of a few seconds in the last minute leaves"
    " no time to prepare it. Much less asks again and again while the drop lasts.",
)
