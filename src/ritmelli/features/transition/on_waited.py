from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.finding_entry import finding_entry
from ritmelli.features.transition.ops.try_again import try_again
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Waited


@on(Waited)
def waited(state: State, event: Waited, /) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage != "due" or transition.burst is None:
        return Outcome(state)
    unmoved = transition.burst == "changed"
    if event.of not in try_again(state, unmoved):
        return Outcome(state)
    displaced = finding_entry(state) is None
    if displaced and not unmoved:
        return Outcome(state.put(replace(transition, burst=None)))
    if displaced or state[PlaybackState].status != "playing":
        return Outcome(state, effects=(event.of,))
    return find_next(state)
