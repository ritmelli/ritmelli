from ritmelli.kernel import Constant

WATCH_S = Constant(
    2.0,
    "s",
    why="Windows does not tell when a device connects; the list is read again this often.",
)
HEADPHONES_AGAIN_S = Constant(
    5.0,
    "s",
    why="Another program can hold the headphones for hours, and each open is refused.",
)
PRESET_AGAIN_MS = Constant(50, "ms", why="Let the old filter release the reply.")
PRESET_ASKS = Constant(20, "asks", why="Outlast a stalled filter's claim.")
PRESET_WAIT_MS = Constant(
    2000, "ms", why="Withdraw an unanswered effect before the caller times out."
)
MODEL_THREADS = Constant(
    2, "threads", why="The downbeat model shares the CPU with a game on the same PC."
)
