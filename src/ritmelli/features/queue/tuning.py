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
    " music. Each one more is a title that an internet drop takes from the list.",
)
NEXT_TRY_AFTER = Constant(
    30.0,
    "s",
    why="With 60, the wait of the similar search, an internet drop of 10 s could leave"
    " a minute of silence. Much less uses up more of the list while the drop lasts.",
)
