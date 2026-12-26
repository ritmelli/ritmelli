from dataclasses import replace

from ritmelli.audio.effects import DeckMoved
from ritmelli.features.library.state import DeckHeard
from ritmelli.features.playback.ops.anchored import anchored
from ritmelli.features.playback.ops.plays import plays
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, Result, State


def cued(state: State, event: DeckMoved, /) -> Outcome[Result]:
    deck = state[PlaybackState]
    if deck.starting or deck.status == "idle":
        return Outcome(state)
    if deck.status == "ended":
        deck = replace(deck, status="playing")
    moved = anchored(state.put(deck), event.frame, event.seconds)
    changed = DeckChanged(moved=True)
    match deck:
        case PlaybackState(track=Track(ref=ref)) if plays(deck):
            heard = DeckHeard(ref, event.seconds, True)
            return Outcome(moved, events=(heard, changed))
        case _:
            return Outcome(moved, events=(changed,))
