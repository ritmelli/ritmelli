from dataclasses import replace

from ritmelli.audio.effects import SeekDeck
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import State


def rewound(state: State, /) -> tuple[State, SeekDeck]:
    deck = state[PlaybackState]
    status = "playing" if deck.status == "ended" else deck.status
    return state.put(replace(deck, status=status)), SeekDeck(0.0)
