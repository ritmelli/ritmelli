from dataclasses import replace

from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State


def no_burst(state: State, /) -> State:
    transition = state[TransitionState]
    if transition.burst is None:
        return state
    if transition.burst == "changed" and transition.stage != "waiting":
        transition = replace(transition, stage="due", qid=None)
    return state.put(replace(transition, burst=None))
