from dataclasses import replace

from ritmelli.audio.effects import SeekDeck
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.transition.ops.sought import sought
from ritmelli.kernel import Outcome, Result, State


def rewound(state: State, /) -> Outcome[Result]:
    deck = state[PlaybackState]
    status = "playing" if deck.status == "ended" else deck.status
    return sought(state.put(replace(deck, status=status)), SeekDeck(0.0))
