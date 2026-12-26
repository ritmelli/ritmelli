from dataclasses import replace

from ritmelli.features.transition.state import TransitionState
from ritmelli.features.transition.tuning import BURST_S
from ritmelli.kernel import Effect, Outcome, Result, State
from ritmelli.ports.clock.effects import Wait


def once_per_burst(state: State, asked: tuple[Effect, ...], /) -> Outcome[Result]:
    transition = state[TransitionState]
    wait = Wait(BURST_S, lane="transition.burst")
    if transition.burst is not None:
        return Outcome(state.put(replace(transition, burst="changed")), effects=(wait,))
    if not asked:
        return Outcome(state)
    return Outcome(
        state.put(replace(transition, burst="asked")), effects=(*asked, wait)
    )
