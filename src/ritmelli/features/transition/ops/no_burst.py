from dataclasses import replace

from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State


def no_burst(state: State, /) -> State:
    transition = state[TransitionState]
    if transition.stage in ("idle", "overlap") and transition.burst is None:
        return state
    left = replace(transition, stage="idle", qid=None, coming=None, burst=None)
    return state.put(left)
