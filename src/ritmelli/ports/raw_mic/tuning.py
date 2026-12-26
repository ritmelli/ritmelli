from ritmelli.kernel import Constant

MUTE_FRESH_S = Constant(
    0.1, "s", why="Under RAW_HOLD_S: what leaves came before the last read began."
)
MUTE_HANG_S = Constant(
    1.0, "s", why="Far over a slow answer, and half of the 2 s a session has to end."
)
MUTE_POLL_S = Constant(
    0.05, "s", why="Two reads fit in MUTE_FRESH_S, so one slow answer stops no voice."
)
RAW_LOOK_S = Constant(0.01, "s", why="The filter writes one block this often.")
RAW_TRY_S = Constant(0.25, "s", why="No ring until a program uses the microphone.")
RAW_KEEP_S = Constant(1.0, "s", why="Who takes the voice this late has stalled.")
AREA_WAIT_S = Constant(
    0.1,
    "s",
    why="After a mute, only a new block shows that the area is alive, and this gives time for several. It ends inside the discard of the gate, so the change to the area cuts no voice that the ring already gives.",
)
AREA_STOPPED_MS = Constant(
    500,
    "ms",
    why="The filter writes a block each 10 ms. Another copy takes the place of one that stalls only after this long, RAW_VOICE_BEAT_MS, and writes nothing for as long again.",
)
