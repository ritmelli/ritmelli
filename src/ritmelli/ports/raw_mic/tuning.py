from ritmelli.kernel import Constant

MUTE_FRESH_S = Constant(
    0.1, "s", why="Under RAW_HOLD_S: what leaves came before the last read began."
)
MUTE_POLL_S = Constant(
    0.05, "s", why="Two reads fit in MUTE_FRESH_S, so one slow answer stops no voice."
)
