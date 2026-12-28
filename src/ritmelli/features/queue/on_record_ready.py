from dataclasses import replace

from ritmelli.features.library.ops.played import played
from ritmelli.features.playback.ops.record_track import record_track
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_deck_asked import deck_asked
from ritmelli.features.queue.state import DeckAsked, RecordReady
from ritmelli.kernel import Outcome, Result, State, on


@on(RecordReady)
def record_ready(state: State, event: RecordReady, /) -> Outcome[Result]:
    match state[PlaybackState]:
        case PlaybackState(
            Track(ref, similar=similar, seed_title=seed),
            anchor=Anchor(seconds=at),
            starting=True,
        ) as deck if ref == event.ref and deck.error is event.refusal:
            record = played(state, f"shelf:{event.record.id}") or event.record
            track = record_track(state, record)
            saved = replace(track, similar=similar, seed_title=seed)
            ask = DeckAsked(saved, at, deck.repeat, deck.status == "paused")
            return deck_asked(state, ask)
        case _:
            return Outcome(state)
