from dataclasses import replace

from ritmelli.audio.effects import DeckFailed
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.features.queue.ops.stream_failed import stream_failed
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolve


@on(DeckFailed)
def deck_failed(state: State, event: DeckFailed, /) -> Outcome[Result]:
    deck = state[PlaybackState]
    track = deck.track
    if track is not None and track.similar and track.ref.startswith("youtube:"):
        if event.of.streaming:
            backup = Resolve(
                track.ref, similar=True, stream_error=event.reason, lane="deck.load"
            )
            return Outcome(state.put(replace(deck, load_sent=False)), reply_on=backup)
    failed = stream_failed(state, event.reason, None)
    again = state[QueueState].retrying or ""
    if failed.rejected and again.startswith("shelf:") and not event.of.streaming:
        over = replace(deck, status="ended", starting=False, load_sent=False)
        return Outcome(no_retries(state.put(over)), events=failed.events)
    return failed
