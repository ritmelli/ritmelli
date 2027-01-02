from ritmelli.kernel.constant import Constant

HEADROOM_BLOCKS = Constant(
    3, "blocks", why="Covers a 6 ms lap at a track change plus an 11 ms collection."
)
RING_RETRY_S = Constant(
    1.0, "s", why="The ring exists only while a microphone with the filter is in use."
)
LIVE_STALE_S = Constant(
    0.5, "s", why="Allow late beats but discard queued speech when the writer dies."
)
CATCH_UP_S = Constant(
    0.2, "s", why="Back from a reader or a late lap, the sound renders on from now."
)
LAP_SLEEP_S = Constant(
    0.002, "s", why="Well inside a block of 10 ms; the 1 ms timer wakes it on time."
)
MIC_MAX = Constant(
    8, "blocks", why="Never more than about 80 ms of delay in the voice."
)
VOICE_TRACK_MAX = Constant(
    32,
    "blocks",
    why="The voice track comes a batch at a time; held to MIC_MAX, the headphones dried or dropped a part in 14% of the blocks.",
)
VOICE_TRACK_REFILL = Constant(
    12,
    "blocks",
    why="Dry, the headphones wait for 120 ms of the voice track, since the time to convert a batch varies from one to the next.",
)
VOICE_ALIVE_S = Constant(
    0.2,
    "s",
    why="The microphone the app opens already carries the music while the filter runs.",
)
AHEAD = Constant(200, "blocks", why="About 2 s of a file decoded ahead of the sound.")
SWAP_BEFORE_END_S = Constant(
    2.0, "s", why="Closer to the end of the track, v0.7.0 let its stream end it."
)
SWAP_PREROLL_S = Constant(
    1.0, "s", why="Past a seek, the decoder matched a read from 0 within 0.65 s."
)
SWAP_WINDOW = Constant(
    4800, "frames", why="ffmpeg's -ss starts an Opus WebM up to 1009 frames early."
)
STREAM_AHEAD = Constant(
    3000, "blocks", why="About 30 s of a stream: it outlasts a freeze and a reconnect."
)
SPLICE_BLOCKS = Constant(
    8000,
    "blocks",
    why="The next track decodes 75 s ahead, and slowed by the most it is stretched it plays for up to 79 s.",
)
NEXT_AHEAD = Constant(
    7500, "blocks", why="The start of the next track is measured and stretched in it."
)
NEXT_MIN = Constant(1000, "blocks", why="10 s of the next track do with the end near.")
NEXT_SOON_S = Constant(20.0, "s", why="So a slow stream does not hold up the handover.")
WAVE_STEP_S = Constant(
    1 / 30,
    "s",
    why="At 60 Hz the visor moves every 2 frames.",
)
WAVE_LOW_HZ = Constant(30, "Hz", why="The low band starts here: kick and bass.")
WAVE_MID_HZ = Constant(
    210,
    "Hz",
    why="The mid band, voice and snare, from the first 30 Hz bin past 200 Hz.",
)
WAVE_HIGH_HZ = Constant(
    2010, "Hz", why="The high band from the first 30 Hz bin past 2000 Hz."
)
WAVE_TOP_HZ = Constant(
    6000,
    "Hz",
    why="Half of 12 kHz, so a waveform worked out at 12 kHz has each band whole.",
)
WAVE_FLOOR_DB = Constant(
    -60, "dB", why="The quietest band a column shows; 0 dB is the loudest."
)
WAVE_LATE_S = Constant(
    2.0,
    "s",
    why="The first columns come once 1 s of the track is read, and the read runs ahead of the sound.",
)
WAVE_CACHE = Constant(
    8,
    "waveforms",
    why="The streams written last, and as many files drawn last; a waveform of 4 min takes about 22 KB.",
)
LOUDNESS_GUESS_S = Constant(8.0, "s", why="A stream with no measure gets a gain early.")
LOUDNESS_LATE_GUESS_S = Constant(30.0, "s", why="A second guess, from more audio.")
LOUDNESS_TARGET = Constant(-11.0, "LUFS", why="The level of Spotify's loud mode.")
LOUDNESS_CEILING_DB = Constant(9.0, "dB", why="Lifts songs down to -20 LUFS; not hiss.")
PUMP_HZ = Constant(15.0, "Hz", why="An event of the sound waits 67 ms at most.")
M1_LOG_BYTES = Constant(
    1048576, "bytes", why="Past this the M1 log starts over and keeps the file before."
)
DRIED_WINDOW_S = Constant(
    60.0,
    "s",
    why="The first dry-out is told at once and the others in one line at the end: at most 2 lines for each window, however many come.",
)
LATE_PER_HOUR = Constant(
    1,
    "blocks/h",
    why="More late blocks than this in an hour of music, with the lap to blame, ask for the sound in a process of its own. v0.7.0 had none on the bench, and the least is 1.",
)
DECAY = Constant(0.85, "per block", why="A meter keeps this much over a silent block.")
LAP_BUCKETS = Constant(200, "buckets", why="One per ms: the last holds 199 ms and up.")
GAIN_RAMP_DB_S = Constant(
    6.0, "dB/s", why="A measure that lands mid-track moves the gain with no jump."
)
DUCK_BACK_DB_S = Constant(
    20.0, "dB/s", why="A duck of 9 dB comes back in 0.45 s, with no jump."
)
LIMIT_AHEAD = Constant(
    96, "frames", why="The cut comes down in a ramp and is whole at the peak."
)
LIMIT_RELEASE_S = Constant(
    0.15, "s", why="A cut lets go this slowly, so it does not pump."
)
QUICK_SOUND_MAX = Constant(8, "sounds", why="Past this, a new sound stops the oldest.")
TONE_S = Constant(0.4, "s", why="The test beep of v0.7.0 is short.")
TONE_HZ = Constant(880.0, "Hz", why="The pitch of the test beep of v0.7.0.")
TONE_DB = Constant(-18.0, "dBFS", why="The peak of the test beep of v0.7.0.")
TONE_RAMP_S = Constant(0.02, "s", why="The beep fades in and out with no click.")
QUICK_SOUND_CACHE = Constant(
    24, "sounds", why="A quick sound played again starts at once, with no decode."
)
QUICK_SOUND_CACHE_MB = Constant(
    512, "MiB", why="A record put in the quick sounds by hand can be a whole song."
)
