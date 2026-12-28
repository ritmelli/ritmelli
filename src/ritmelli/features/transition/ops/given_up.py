from dataclasses import replace

from ritmelli.features.transition.ops.try_again import try_again
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State


def given_up(state: State, stage: str, /, again: bool = False) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage != stage:
        return Outcome(state)
    if again and (waits := try_again(state)):
        due = replace(transition, stage="due", burst="asked")
        return Outcome(state.put(due), effects=waits)
    left = state.put(replace(transition, stage="due", qid=None))
    return Outcome(left)
