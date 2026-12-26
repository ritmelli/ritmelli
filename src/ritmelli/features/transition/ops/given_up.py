from dataclasses import replace

from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State


def given_up(state: State, stage: str, /) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage != stage or transition.burst == "changed":
        return Outcome(state)
    return Outcome(state.put(replace(transition, stage="idle", qid=None)))
