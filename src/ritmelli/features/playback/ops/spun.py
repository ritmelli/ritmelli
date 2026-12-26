from dataclasses import replace

from ritmelli.audio.effects import DeckResumed
from ritmelli.features.library.state import DeckHeard
from ritmelli.features.playback.ops.anchored import anchored
from ritmelli.features.playback.ops.plays import plays
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.kernel import Outcome, Result, State


def spun(state: State, event: DeckResumed, /) -> Outcome[Result]:
    deck = state[PlaybackState]
    match deck:
        case PlaybackState(track=Track(ref=ref)) if plays(deck):
            playing = state.put(replace(deck, status="playing"))
            going = anchored(playing, event.frame, event.seconds)
            return Outcome(going, events=(DeckHeard(ref, event.seconds, True),))
        case _:
            return Outcome(state)
