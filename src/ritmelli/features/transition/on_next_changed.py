from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.ops.prepared import drop_if_prepared
from ritmelli.features.transition.ops.try_again import finding_entry
from ritmelli.features.transition.ops.upcoming import upcoming
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(NextChanged)
def next_changed(state: State, event: NextChanged, /) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage not in ("due", "finding", "planning", "armed"):
        return Outcome(state, effects=() if event.retry else upcoming(state))
    if state[PlaybackState].starting:
        return Outcome(state.put(TransitionState()), drop_if_prepared(state))
    same = finding_entry(state)
    if event.retry:
        if same and same.similar == event.retry.of.similar:
            return resolve_failed(state, event.retry)
        return Outcome(state)
    if same and (transition.stage != "due" or transition.burst is not None):
        return Outcome(state)
    if same and state[PlaybackState].status != "playing":
        return given_up(state, "due", again=True)
    found = find_next(state.put(replace(transition, coming=None)))
    drop = drop_if_prepared(state)
    return replace(found, effects=(*drop, *found.effects))
