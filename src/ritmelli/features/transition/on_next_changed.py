from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.prepared import prepared
from ritmelli.features.transition.ops.quiet import quiet
from ritmelli.features.transition.ops.upcoming import upcoming
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(NextChanged)
def next_changed(state: State, _event: NextChanged, /) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage in ("idle", "overlap"):
        return Outcome(state)
    qids = [each.qid for each in state[QueueState].items]
    planned = prepared(state)
    usable = qids[:1] if planned else qids
    kept = transition.stage == "waiting" or transition.qid in usable
    drop = (DropTransition(),) if planned and not kept else ()
    left = replace(transition, coming=None, stage="due", qid=None)
    if transition.burst is not None:
        changed = replace(transition if kept else left, burst="changed")
        return Outcome(state.put(changed), effects=(*drop, quiet()))
    if transition.stage == "waiting":
        early = upcoming(state)
        asked = replace(transition, burst="asked") if early else transition
        return Outcome(state.put(asked), effects=(*early, quiet()) if early else ())
    if kept and qids[0] == transition.qid:
        return Outcome(state)
    if not qids:
        return Outcome(state.put(left), effects=drop)
    found = find_next(state.put(replace(left, burst="asked")))
    return replace(found, effects=(*drop, *found.effects, quiet()))
