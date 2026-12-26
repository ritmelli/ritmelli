from dataclasses import replace

from ritmelli.audio.effects import DeckFed
from ritmelli.features.playback.ops.plays import plays
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, Result, State, on


@on(DeckFed)
def deck_fed(state: State, _event: DeckFed, /) -> Outcome[Result]:
    deck = state[PlaybackState]
    if not plays(deck):
        return Outcome(state)
    return Outcome(state.put(replace(deck, status="playing")))
