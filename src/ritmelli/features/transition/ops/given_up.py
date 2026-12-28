from dataclasses import replace

from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.try_again import try_again
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State


def given_up(state: State, stage: str, /, again: bool = False) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage != stage:
        return Outcome(state)
    left = state.put(replace(transition, stage="due", qid=None))
    first = [each.qid for each in state[QueueState].items[:1]]
    waits = try_again(state) if again and first == [transition.qid] else ()
    return Outcome(left, effects=waits)


def moved_lookup(state: State, ref: str, /) -> Outcome[Result]:
    qid = state[TransitionState].qid
    if any(e.qid == qid and e.ref == ref for e in state[QueueState].items):
        return given_up(state, "finding")
    return Outcome(state)
