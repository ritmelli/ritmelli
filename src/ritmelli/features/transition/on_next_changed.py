from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.prepared import prepared
from ritmelli.features.transition.ops.upcoming import upcoming
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.features.transition.tuning import BURST_S
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Wait


def _wait() -> Wait:
    return Wait(BURST_S, lane="transition.burst")


@on(NextChanged)
def next_changed(state: State, _event: NextChanged, /) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage not in ("due", "finding", "planning", "armed"):
        return Outcome(state, effects=upcoming(state))
    items = state[QueueState].items
    if items and items[0].qid == transition.qid:
        arm = transition.armed if transition.stage == "armed" else None
        if not arm or arm.entry.similar == items[0].similar:
            return Outcome(state, (_wait(),) if transition.burst else ())
    drop = (DropTransition(),) if prepared(state) else ()
    if not items or transition.stage != "finding":
        transition = replace(transition, coming=None, stage="due", qid=None)
    if not items and transition.burst is None:
        return Outcome(state.put(transition), effects=drop)
    wait = _wait()
    if transition.burst is not None:
        return Outcome(state.put(replace(transition, burst="changed")), (*drop, wait))
    found = find_next(state.put(replace(transition, burst="asked")))
    return Outcome(found.state, (*drop, *found.effects, wait))
