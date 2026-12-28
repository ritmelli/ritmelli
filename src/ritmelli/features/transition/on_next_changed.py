from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.prepared import prepared
from ritmelli.features.transition.ops.upcoming import upcoming
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(NextChanged)
def next_changed(state: State, _event: NextChanged, /) -> Outcome[Result]:
    transition = state[TransitionState]
    if state[PlaybackState].status == "idle":
        return Outcome(state)
    if transition.stage not in ("due", "finding", "planning", "armed"):
        return Outcome(state, effects=upcoming(state))
    items = state[QueueState].items
    if items and items[0].qid == transition.qid:
        arm = transition.armed if transition.stage == "armed" else None
        if not arm or arm.entry.similar == items[0].similar:
            return Outcome(state)
    found = find_next(state.put(replace(transition, coming=None, qid=None)))
    drop = (DropTransition(),) if prepared(state) else ()
    return replace(found, effects=(*drop, *found.effects))
