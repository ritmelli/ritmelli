from ritmelli.features.playback.ops.stream_again import stream_again
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.features.queue.ops.retire import Replay, retire
from ritmelli.features.queue.ops.stream_failed import stream_failed
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, Result, State, message, on
from ritmelli.sources.effects import ResolveFailed


@on(ResolveFailed)
def resolve_failed(state: State, event: ResolveFailed, /) -> Outcome[Result]:
    if isinstance(state[QueueState].waiting, Replay) and event.again is None:
        state = no_retries(retire(state)[0])
    waiting = message(__name__, "queue.stream_refused", detail=event.reason)
    return stream_again(state, event) or stream_failed(state, event.reason, waiting)
