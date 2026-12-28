from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.ops.prepared import prepared
from ritmelli.features.transition.ops.try_again import finding_entry
from ritmelli.features.transition.ops.upcoming import upcoming
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(NextChanged)
def next_changed(state: State, event: NextChanged, /) -> Outcome[Result]:
    transition = state[TransitionState]
    same = finding_entry(state)
    if event.retry:
        return resolve_failed(state, event.retry) if same else Outcome(state)
    if transition.stage not in ("due", "finding", "planning", "armed"):
        return Outcome(state, effects=upcoming(state))
    if state[PlaybackState].starting:
        found = Outcome[Result](state.put(TransitionState()))
    elif same and (transition.stage != "due" or transition.burst is not None):
        return Outcome(state)
    elif same and state[PlaybackState].status != "playing":
        return given_up(state, "due", again=True)
    else:
        found = find_next(state.put(replace(transition, coming=None)))
    drop = (DropTransition(),) if prepared(state) else ()
    return replace(found, effects=(*drop, *found.effects))
