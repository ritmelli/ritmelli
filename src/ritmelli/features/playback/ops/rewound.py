from dataclasses import replace

from ritmelli.audio.effects import SeekDeck
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.transition.ops.no_burst import no_burst
from ritmelli.kernel import State


def rewound(state: State, /) -> tuple[State, SeekDeck]:
    deck = state[PlaybackState]
    status = "playing" if deck.status == "ended" else deck.status
    return no_burst(state).put(replace(deck, status=status)), SeekDeck(0.0)
