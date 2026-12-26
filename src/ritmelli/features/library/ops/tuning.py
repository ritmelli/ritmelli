from ritmelli.kernel import Constant

RETRY = Constant(
    1.0,
    "s",
    why="While the transition is planned, or the library or the autoplay analyzes a"
    " track, the other looks again this often for the track it holds, and analyzes it"
    " once both are done, as the one tempo watcher of v0.7.0 did.",
)
FAILED_AGAIN_AFTER = Constant(
    600.0,
    "s",
    why="A record or a stream whose analysis failed, on a file that fails each time, a"
    " stream that was down or a network that dropped, is asked again after this, as"
    " v0.7.0 did. Sooner, it takes the one analysis child of the app again and again."
    " A failed lookup of the album track of a similar clip waits as long, as in v0.7.0.",
)
NEWEST_ROWS = Constant(
    500,
    "rows",
    why="The tempos, the album tracks and the loudness kept by video each keep this"
    " many of their newest rows, and the older ones in use. A long night adds about 87"
    " tempos, so this is about a week of evenings; a video with no row is measured or"
    " looked up again, once. Each new order of the queue walks the tempos, and each"
    " change of the state sends the three lists to the page: with 500 rows a press"
    " costs 3 ms of CPU more than with none, and with 5000 it costs 33 ms more. v0.7.0"
    " kept every row.",
)
