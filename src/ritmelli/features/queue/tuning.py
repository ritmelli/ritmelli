from ritmelli.kernel import Constant

CHANNEL_AFTER = Constant(
    3.0,
    "s",
    why="A track skipped in its first seconds takes no reserve for its channel.",
)
FAILURES_BEFORE_WAIT = Constant(
    3,
    "tracks",
    why="A removed video or two in a row is normal in a radio, and must not stop the"
    " music. Each one more is a title lost when YouTube refuses them all.",
)
FIRST_WAIT = Constant(2.0, "s", why="Most drops end in seconds. Each wait doubles.")
LONGEST_WAIT = Constant(30.0, "s", why="The music is back this soon after a long drop.")
MOST_TRIES = Constant(23, "tries", why="10 minutes of waits. A router restarts sooner.")
NEXT_TRY_AFTER = Constant(
    30.0,
    "s",
    why="With 60, the music could come back a minute after the internet. Much less uses"
    " up more of the list while YouTube refuses each video.",
)
SKIP_TIMEOUT = Constant(20.0, "s", why="Resolving a stream tries three times.")
