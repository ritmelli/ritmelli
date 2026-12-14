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
