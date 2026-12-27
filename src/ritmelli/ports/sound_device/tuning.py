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
PRESET_AGAIN_MS = Constant(
    50,
    "ms",
    why="The filter of the old microphone answers until its next block, 10 ms later.",
)
PRESET_ASKS = Constant(
    20, "asks", why="One that hangs keeps the answer for 500 ms: 20 asks last 1 s."
)
MODEL_THREADS = Constant(
    2, "threads", why="The downbeat model shares the CPU with a game on the same PC."
)
