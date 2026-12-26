from ritmelli.kernel import Constant

PREPARE_S = Constant(
    180.0,
    "s",
    why="With 60 s, on a busy PC, the plan came after the outgoing ramp began.",
)
BURST_S = Constant(
    1.0,
    "s",
    why="Presses in a row come closer than this, and near the end of a track the"
    " second one and each one after it lose this much of the time to prepare the next.",
)
