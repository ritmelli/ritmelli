from dataclasses import replace

from ritmelli.audio.effects import DeckFailed, LoadDeck
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.stream_failed import saving, stream_failed
from ritmelli.features.queue.ops.video_id import VIDEO
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolve


def _has_backup(state: State, track: Track, load: LoadDeck) -> bool:
    if track.similar:
        return track.ref.startswith("youtube:") and load.streaming
    whole = VIDEO.fullmatch(track.ref.removeprefix("youtube:")) and track.duration
    return bool(whole and load.over_http and not saving(state, track.ref))


@on(DeckFailed)
def deck_failed(state: State, event: DeckFailed, /) -> Outcome[Result]:
    deck = state[PlaybackState]
    track = deck.track
    if track is not None and _has_backup(state, track, event.of):
        asked = Resolve(track.ref, similar=track.similar, lane="deck.load")
        backup = replace(asked, stream_error=event.reason)
        return Outcome(state.put(replace(deck, load_sent=False)), reply_on=backup)
    return stream_failed(state, event.reason, None)
