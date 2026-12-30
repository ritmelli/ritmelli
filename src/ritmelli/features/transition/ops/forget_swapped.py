from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.prepared import prepared
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State


def forget_swapped(before: State, after: State, /) -> Outcome[Result]:
    transition = after[TransitionState]
    old, new = (
        [
            (each.ref, each.similar)
            for each in state[QueueState].items
            if each.qid == transition.qid
        ]
        for state in (before, after)
    )
    if old == new:
        return Outcome(after)
    left = replace(transition, coming=None, stage="due", qid=None)
    drop = (DropTransition(),) if prepared(after) else ()
    return Outcome(after.put(left), effects=drop)
