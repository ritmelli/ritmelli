from dataclasses import replace

from ritmelli.audio.effects import NO_AUDIO, DeckFailed
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.started_over import started_over
from ritmelli.features.queue.ops.stream_failed import stream_failed
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolve


@on(DeckFailed)
def deck_failed(state: State, event: DeckFailed, /) -> Outcome[Result]:
    deck = state[PlaybackState]
    track = deck.track
    if event.reason == NO_AUDIO and (over := started_over(state)):
        return over
    if track is not None and track.similar and track.ref.startswith("youtube:"):
        if event.of.streaming:
            backup = Resolve(
                track.ref, similar=True, stream_error=event.reason, lane="deck.load"
            )
            return Outcome(state.put(replace(deck, load_sent=False)), reply_on=backup)
    return stream_failed(state, event.reason, None)
