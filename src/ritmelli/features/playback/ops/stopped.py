from dataclasses import replace

from ritmelli.audio.effects import SilenceQuickSounds, StopDeck
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.no_retries import ends_internet_wait, no_retries
from ritmelli.features.queue.ops.waits_for_similar import ends_wait
from ritmelli.kernel import Effect, State


def stopped(state: State, /) -> tuple[State, tuple[Effect, ...]]:
    effects = (
        StopDeck(lane="deck.load"),
        SilenceQuickSounds(lane="quick.find"),
        SilenceQuickSounds(lane="queue.again"),
    )
    uncounted = replace(state[AutoplayState], counted=None)
    emptied = PlaybackState(next_play=state[PlaybackState].next_play)
    left = ends_internet_wait(ends_wait(state.put(emptied).put(uncounted)))
    return no_retries(left), effects
