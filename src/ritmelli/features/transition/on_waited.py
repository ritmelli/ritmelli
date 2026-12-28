from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.try_again import try_again
from ritmelli.features.transition.state import BurstEnded, TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Waited


@on(Waited)
def waited(state: State, event: Waited, /) -> Outcome[Result]:
    burst = state[TransitionState].burst
    if event.of.lane == "transition.burst" and burst:
        return Outcome(state, events=(BurstEnded(event.of, state[QueueState]),))
    if burst == "changed":
        return Outcome(state)
    if state[TransitionState].stage != "due" or event.of not in try_again(state):
        return Outcome(state)
    if state[PlaybackState].status != "playing":
        return Outcome(state, effects=(event.of,))
    return find_next(state)
