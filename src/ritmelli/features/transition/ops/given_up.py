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


def failed_lookup(state: State, moved: str | None = None, /) -> Outcome[Result] | None:
    mix = state[TransitionState]
    if moved is None:
        return given_up(state, "finding") if mix.burst == "changed" else None
    held = any(e.qid == mix.qid and e.ref == moved for e in state[QueueState].items)
    return given_up(state, "finding") if held else None
