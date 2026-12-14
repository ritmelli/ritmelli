from ritmelli.kernel import Constant

STOP_S = Constant(
    5,
    "s",
    why="Far longer than a stopped child takes to exit: one still alive by then is"
    " stuck, and is killed.",
)
RING_WAIT_S = Constant(
    10, "s", why="The app opens the microphone first: no ring by then means no filter."
)
RING_WAIT_STEP_S = Constant(
    0.25, "s", why="A try is one call to Windows, so the child tries often."
)
