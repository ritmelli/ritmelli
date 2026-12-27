from dataclasses import replace

from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State


def no_burst(state: State, /) -> State:
    transition = state[TransitionState]
    if transition.burst is None:
        return state
    if transition.stage in ("due", "finding"):
        transition = replace(transition, stage="idle", qid=None)
    return state.put(replace(transition, burst=None))
