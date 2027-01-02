from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, Result, State


def song_failed(state: State, key: str, /, **params: str) -> Outcome[Result]:
    """A song that played and was asked for again goes to the history, unless it was
    deleted, and gives its place to the next one, unless on pause."""
    left = no_retries(state)
    if not state[QueueState].retrying:
        return play_failed(left, key, **params)
    went = went_on(left) if state[PlaybackState].status == "loading" else None
    return went or play_failed(retire(left)[0], key, **params)
