from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.try_again import AfterUnmoved, try_again
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Waited


@on(Waited)
def waited(state: State, event: Waited, /) -> Outcome[Result]:
    unmoved = isinstance(event.of.lane, AfterUnmoved)
    transition = state[TransitionState]
    if transition.stage != "due":
        return Outcome(state)
    if transition.burst != "asked" and transition.qid is not None:
        return Outcome(state)
    if event.of not in try_again(state, unmoved):
        return Outcome(state)
    if state[PlaybackState].status != "playing":
        return Outcome(state, effects=(event.of,))
    return find_next(state)
