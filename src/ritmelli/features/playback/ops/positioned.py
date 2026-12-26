from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.kernel import State


def positioned(state: State, /) -> Track | None:
    deck = state[PlaybackState]
    if deck.status == "ended" or deck.starting:
        return None
    return deck.track
