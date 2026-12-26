from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.once_per_burst import once_per_burst
from ritmelli.features.transition.ops.prepared import prepared
from ritmelli.features.transition.ops.upcoming import upcoming
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(NextChanged)
def next_changed(state: State, event: NextChanged, /) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage == "waiting":
        return once_per_burst(state, upcoming(state))
    if transition.stage not in ("due", "finding", "planning", "armed"):
        return Outcome(state)
    found = find_next(state.put(replace(transition, coming=None, qid=None)))
    if found.state[TransitionState].qid == transition.qid and not event.swapped:
        return Outcome(state)
    drop = (DropTransition(),) if prepared(state) else ()
    asked = once_per_burst(found.state, found.effects)
    return replace(asked, effects=(*drop, *asked.effects))
