from ritmelli.kernel import Constant

WATCH_S = Constant(
    2.0,
    "s",
    why="Windows does not tell when a device connects; the list is read again this often.",
)
MODEL_THREADS = Constant(
    2, "threads", why="The downbeat model shares the CPU with a game on the same PC."
)
