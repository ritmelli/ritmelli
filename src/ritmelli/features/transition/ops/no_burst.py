from dataclasses import replace

from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State


def no_burst(state: State, /) -> State:
    mix = state[TransitionState]
    if mix.stage in ("idle", "overlap") and mix.burst is None:
        return state
    return state.put(replace(mix, stage="idle", qid=None, coming=None, burst=None))
