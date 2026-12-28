from dataclasses import replace

from ritmelli.audio.effects import SilenceQuickSounds, StopDeck
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.no_retries import ends_internet_wait
from ritmelli.features.queue.ops.waits_for_similar import ends_wait
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Effect, State


def stopped(state: State, /) -> tuple[State, tuple[Effect, ...]]:
    effects = (
        StopDeck(lane="deck.load"),
        SilenceQuickSounds(lane="quick.find"),
        SilenceQuickSounds(lane="queue.again"),
    )
    uncounted = replace(state[AutoplayState], counted=None)
    emptied = PlaybackState(next_play=state[PlaybackState].next_play)
    transition = state[TransitionState]
    if transition.stage == "finding":
        state = state.put(replace(transition, stage="idle", qid=None))
    return ends_internet_wait(ends_wait(state.put(emptied).put(uncounted))), effects
