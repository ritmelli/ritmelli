from dataclasses import replace

from ritmelli.audio.effects import DropTransition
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
    found = find_next(state.put(replace(transition, coming=None, qid=None)))
    if found.state[TransitionState].qid == transition.qid and not event.swapped:
        return Outcome(state)
    drop = (DropTransition(),) if prepared(state) else ()
    if not found.effects and transition.burst is None:
        return replace(found, effects=drop)
    wait = Wait(BURST_S, lane="transition.burst")
    if transition.burst is not None:
        pending = replace(found.state[TransitionState], burst="changed")
        return Outcome(found.state.put(pending), (*drop, wait))
    asked = replace(found.state[TransitionState], burst="asked")
    return Outcome(found.state.put(asked), (*drop, *found.effects, wait))
