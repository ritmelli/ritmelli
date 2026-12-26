from ritmelli.kernel.constant import Constant

RAW_HOLD_S = Constant(
    0.15,
    "s",
    why="A mute shows in the ring sooner than this even at worst: a heartbeat as old as APP_FRESH_MS, one step of 16 ms of the Windows clock, a gap of LOOK_GAP_S between two looks and 15 ms for the lap in course.",
)
RAW_DISCARD_S = Constant(
    0.5,
    "s",
    why="What the filter gets right after a mute ends was said before it ended, so the gate waits this long and also drops this much sound. By time alone, an old block that a stalled filter gives late would leave; by sound alone, old sound that comes all at once would. The slowest microphone measured, a Bluetooth one, comes about 90 ms late; one about as late as the discard would leak.",
)
APP_FRESH_MS = Constant(
    60,
    "ms",
    why="The app beats at each lap, and the Windows clock moves 16 ms at a time. An older beat is an app that stalled, maybe with a mute to apply.",
)
LOOK_GAP_S = Constant(
    0.04,
    "s",
    why="After a longer gap the PC may have starved the app too, and its first beat can still carry the permission from before a mute.",
)
VOICE_FRESH_MS = Constant(
    100,
    "ms",
    why="The filter beats at each block of 10 ms. After a longer stop, what it gives may be older than the discard covers.",
)
