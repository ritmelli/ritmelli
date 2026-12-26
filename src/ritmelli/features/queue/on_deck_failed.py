from dataclasses import replace

from ritmelli.audio.effects import DeckFailed, LoadDeck
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.stream_failed import saving, stream_failed
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolve


def _has_backup(state: State, track: Track, load: LoadDeck) -> bool:
    if track.similar:
        return load.streaming
    live = not track.duration
    if live or saving(state, track.ref):
        return False
    return load.stream.startswith("http")


@on(DeckFailed)
def deck_failed(state: State, event: DeckFailed, /) -> Outcome[Result]:
    deck = state[PlaybackState]
    track = deck.track
    if track is not None and track.ref.startswith("youtube:"):
        if _has_backup(state, track, event.of):
            backup = Resolve(
                track.ref,
                similar=track.similar,
                stream_error=event.reason,
                lane="deck.load",
            )
            return Outcome(state.put(replace(deck, load_sent=False)), reply_on=backup)
    return stream_failed(state, event.reason, None)
