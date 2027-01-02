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
MOST_PASSED = Constant(
    2,
    "songs",
    why="A removed video or two in a row is normal in a radio. More would use up the"
    " list of similar songs while YouTube refuses them all.",
)
QUIET_AFTER = Constant(
    1.0,
    "s",
    why="A person who moves or removes songs one after the other takes less than this"
    " between two. A longer wait leaves less time to prepare the transition.",
)
