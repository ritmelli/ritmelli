from dataclasses import replace

from ritmelli.features.transition.ops.drop_if_prepared import drop_if_prepared
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.finding_entry import finding_entry
from ritmelli.features.transition.ops.upcoming import upcoming
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(NextChanged)
def next_changed(state: State, event: NextChanged, /) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage not in ("due", "finding", "planning", "armed"):
        return Outcome(state, effects=upcoming(state))
    same = finding_entry(state) is not None and event.swapped != transition.qid
    if same and (transition.stage != "due" or transition.burst is not None):
        return Outcome(state)
    cleared = state.put(replace(transition, coming=None))
    found = find_next(cleared, retry=same)
    return replace(found, effects=(*drop_if_prepared(state), *found.effects))
