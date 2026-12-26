from ritmelli.kernel import Constant

MUTE_FRESH_S = Constant(
    0.1, "s", why="Under RAW_HOLD_S: what leaves came before the last read began."
)
MUTE_HANG_S = Constant(
    1.0, "s", why="Far over a slow answer, and half of the 2 s a session has to end."
)
MUTE_POLL_S = Constant(
    0.05, "s", why="No voice stops while two answers fit in half of MUTE_FRESH_S."
)
