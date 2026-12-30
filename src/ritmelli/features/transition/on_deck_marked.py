from dataclasses import replace

from ritmelli.audio.effects import DeckMarked
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(DeckMarked)
def deck_marked(state: State, _event: DeckMarked, /) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage != "waiting":
        return Outcome(state)
    asked = None if transition.burst is None else "asked"
    return find_next(state.put(replace(transition, burst=asked)))
