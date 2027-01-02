from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State


def _on_next_deck(state: State, ref: str, /) -> bool:
    transition = state[TransitionState]
    return transition.armed is not None and transition.armed.entry.ref == ref


def in_use(state: State, ref: str, /) -> bool:
    deck = state[PlaybackState]
    on_deck = deck.track is not None and deck.track.ref == ref
    on_top = any(sound.ref == ref for sound in deck.on_top)
    return on_deck or on_top or _on_next_deck(state, ref)
