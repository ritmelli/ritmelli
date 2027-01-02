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
LET_GO_S = Constant(
    0.15,
    "s",
    why="The filter of the old microphone lets go of the voice effect in its next block, and the news that nobody reads waits for a turn of PUMP_HZ.",
)
ANSWER_S = Constant(
    0.03,
    "s",
    why="A filter answers a voice effect in its next block, every 10 ms, or never.",
)
MODEL_THREADS = Constant(
    2, "threads", why="The downbeat model shares the CPU with a game on the same PC."
)
