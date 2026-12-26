from dataclasses import replace

from ritmelli.audio.effects import DeckStarved
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, Result, State, on


@on(DeckStarved)
def deck_starved(state: State, _event: DeckStarved, /) -> Outcome[Result]:
    deck = state[PlaybackState]
    if deck.status != "playing":
        return Outcome(state)
    return Outcome(state.put(replace(deck, status="loading")))
