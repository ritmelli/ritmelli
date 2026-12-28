from dataclasses import replace

from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.drop_if_prepared import drop_if_prepared
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.upcoming import upcoming
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(NextChanged)
def next_changed(state: State, event: NextChanged, /) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage not in ("due", "finding", "planning", "armed"):
        return Outcome(state, effects=upcoming(state))
    first = state[QueueState].items[:1]
    same_due = (
        transition.stage == "due"
        and not event.swapped
        and transition.qid is not None
        and bool(first)
        and first[0].qid == transition.qid
    )
    if same_due and transition.burst is not None:
        return Outcome(state)
    found = find_next(
        state.put(replace(transition, coming=None, qid=None)),
        retry=same_due and transition.burst is None,
    )
    if (
        found.state[TransitionState].qid == transition.qid
        and transition.stage != "due"
        and not event.swapped
    ):
        return Outcome(state)
    return replace(found, effects=(*drop_if_prepared(state), *found.effects))
