from dataclasses import replace

from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.possible import possible
from ritmelli.features.transition.ops.upcoming import upcoming
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Waited


@on(Waited)
def waited(state: State, event: Waited, /) -> Outcome[Result]:
    if event.of.lane != "transition.burst":
        return Outcome(state)
    transition = state[TransitionState]
    ended = state.put(replace(transition, burst=None))
    if transition.burst != "changed" or possible(state) is None:
        return Outcome(ended)
    if transition.stage == "waiting":
        return Outcome(ended, effects=upcoming(ended))
    return find_next(ended)
