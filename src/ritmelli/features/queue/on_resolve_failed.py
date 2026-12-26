from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.ops.stream_again import stream_again
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.stream_failed import stream_failed
from ritmelli.kernel import Outcome, Result, State, message, on
from ritmelli.sources.effects import ResolveFailed


@on(ResolveFailed)
def resolve_failed(state: State, event: ResolveFailed, /) -> Outcome[Result]:
    deck, of = state[PlaybackState], event.of
    if deck.track and deck.track.ref == of.ref and of.stream_error and not deck.backup:
        return Outcome(state, result=NowPlaying(of.ref, deck.track.title))
    waiting = message(__name__, "queue.stream_refused", detail=event.reason)
    return stream_again(state, event) or stream_failed(state, event.reason, waiting)
