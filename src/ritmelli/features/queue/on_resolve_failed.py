from dataclasses import replace

from ritmelli.audio.effects import AdoptDeck, PauseDeck
from ritmelli.features.playback.ops.stream_again import stream_again
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.features.queue.ops.started_over import started_over
from ritmelli.features.queue.ops.stream_failed import stream_failed
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, Result, State, message, on
from ritmelli.sources.effects import ResolveFailed
from ritmelli.sources.offline import offline


@on(ResolveFailed)
def resolve_failed(state: State, event: ResolveFailed, /) -> Outcome[Result]:
    waiting = message(__name__, "queue.stream_refused", detail=event.reason)
    return (
        stream_again(state, event)
        or _dropped_stream_again(state, event)
        or stream_failed(state, event.reason, waiting)
    )


def _dropped_stream_again(
    state: State, failed: ResolveFailed, /
) -> Outcome[Result] | None:
    on_deck = not (state[QueueState].waiting or failed.of.stream_error)
    over = started_over(state) if on_deck and not offline(failed.reason) else None
    if over is None:
        return None
    left = no_retries(over.state)
    deck = replace(left[PlaybackState], starting=False)
    effects = (AdoptDeck(lane="deck.load"), *over.effects)
    if deck.status == "paused":
        return Outcome(left.put(deck), effects=(*effects, PauseDeck()))
    return Outcome(left.put(replace(deck, status="playing")), effects=effects)
