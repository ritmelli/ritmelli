from ritmelli.kernel import Constant

MUTE_FRESH_S = Constant(
    0.07, "s", why="With RAW_HOLD_S, covers a notice of Windows up to 80 ms late."
)
