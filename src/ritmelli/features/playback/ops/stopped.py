from dataclasses import replace

from ritmelli.audio.effects import SilenceQuickSounds, StopDeck
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import State


def stopped(state: State, /) -> tuple[State, tuple[StopDeck, SilenceQuickSounds]]:
    effects = (StopDeck(lane="deck.load"), SilenceQuickSounds(lane="quick.find"))
    uncounted = replace(state[AutoplayState], counted=None)
    emptied = PlaybackState(next_play=state[PlaybackState].next_play)
    return state.put(emptied).put(uncounted), effects
