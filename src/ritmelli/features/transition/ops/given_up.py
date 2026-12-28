from dataclasses import replace

from ritmelli.features.transition.ops.finding_entry import finding_entry
from ritmelli.features.transition.ops.try_again import try_again
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State


def given_up(
    state: State, stage: str, /, again: bool = False, unmoved: bool = False
) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage != stage:
        return Outcome(state)
    retry = unmoved or (again and (stage == "finding" or finding_entry(state)))
    waits = try_again(state, unmoved) if retry else ()
    burst = "changed" if unmoved else "asked" if waits else None
    qid = transition.qid if burst else None
    left = state.put(replace(transition, stage="due", qid=qid, burst=burst))
    return Outcome(left, effects=waits)
