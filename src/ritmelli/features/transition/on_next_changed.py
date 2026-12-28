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


@on(NextChanged)
def next_changed(state: State, event: NextChanged, /) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage not in ("due", "finding", "planning", "armed"):
        return Outcome(state, effects=upcoming(state))
    items = state[QueueState].items
    arm = transition.armed if transition.stage == "armed" else None
    same = items and items[0].qid == transition.qid
    keep = same and (not arm or arm.entry.similar == items[0].similar)
    drop = (DropTransition(),) if not keep and prepared(state) else ()
    if not keep and (not items or transition.stage != "finding"):
        transition = replace(transition, coming=None, stage="due", qid=None)
    if not transition.burst and (keep or not items):
        return Outcome(state.put(transition), effects=drop)
    wait = Wait(BURST_S, lane="transition.burst")
    if keep and not (event.swapped and transition.stage == "finding"):
        return Outcome(state, (wait,))
    if transition.burst is not None:
        return Outcome(state.put(replace(transition, burst="changed")), (*drop, wait))
    found = find_next(state.put(replace(transition, burst="asked")))
    return Outcome(found.state, (*drop, *found.effects, wait))
