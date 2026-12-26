from dataclasses import replace

from ritmelli.audio.effects import SilenceQuickSounds, StopDeck
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.kernel import Effect, State


def stopped(state: State, /) -> tuple[State, tuple[Effect, ...]]:
    effects = (
        StopDeck(lane="deck.load"),
        SilenceQuickSounds(lane="quick.find"),
        SilenceQuickSounds(lane="queue.again"),
    )
    uncounted = replace(state[AutoplayState], counted=None)
    emptied = PlaybackState(next_play=state[PlaybackState].next_play)
    state = no_retries(state)
    return state.put(emptied).put(uncounted), effects
