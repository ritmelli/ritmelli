from ritmelli.kernel import Constant

MUTE_FRESH_S = Constant(
    0.07, "s", why="With RAW_HOLD_S, covers a notice of Windows up to 80 ms late."
)
MUTE_HANG_S = Constant(
    1.0, "s", why="Far over a slow answer, and half of the 2 s a session has to end."
)
MUTE_POLL_S = Constant(0.02, "s", why="No voice stops while two answers fit in 50 ms.")
MUTE_SEARCH_S = Constant(
    0.25, "s", why="A search lists all microphones, and a virtual one never has a read."
)
