from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, Result, State


def no_audio(state: State, /) -> Outcome[Result]:
    """A song that played and was asked for again gives its place to the next one."""
    left = no_retries(state)
    again = state[QueueState].retrying and state[PlaybackState].status == "loading"
    went = went_on(left) if again else None
    return went or play_failed(left, "queue.audio_missing")
