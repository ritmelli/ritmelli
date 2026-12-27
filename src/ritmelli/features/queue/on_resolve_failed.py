from ritmelli.features.playback.ops.stream_again import stream_again
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.stream_failed import stream_failed
from ritmelli.kernel import Outcome, Rejected, Result, State, message, on
from ritmelli.sources.effects import ResolveFailed


@on(ResolveFailed)
def resolve_failed(state: State, event: ResolveFailed, /) -> Outcome[Result]:
    if event.of.stream_error is not None and not state[PlaybackState].backup:
        return Outcome(state, rejected=Rejected("kernel.superseded"))
    waiting = message(__name__, "queue.stream_refused", detail=event.reason)
    return stream_again(state, event) or stream_failed(state, event.reason, waiting)
