from dataclasses import replace

from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait


def given_up(
    state: State, stage: str, /, waits: tuple[Wait, ...] = ()
) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage != stage:
        return Outcome(state)
    left = state.put(replace(transition, stage="due", qid=None))
    first = [each.qid for each in state[QueueState].items[:1]]
    return Outcome(left, effects=waits if first == [transition.qid] else ())
