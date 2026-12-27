from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.possible import possible
from ritmelli.features.transition.ops.try_again import try_again
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Waited


@on(Waited)
def waited(state: State, event: Waited, /) -> Outcome[Result]:
    if event.of.lane == "transition.burst":
        transition = state[TransitionState]
        items = state[QueueState].items
        first = items[0].qid if items else None
        if first != transition.qid and (
            transition.qid is not None or transition.burst == "changed"
        ):
            return Outcome(state)
        ended = state.put(replace(transition, burst=None))
        if transition.burst != "changed" or possible(state) is None:
            return Outcome(ended)
        return find_next(ended)
    if state[TransitionState].stage != "due" or event.of not in try_again(state):
        return Outcome(state)
    if state[PlaybackState].status != "playing":
        return Outcome(state, effects=(event.of,))
    return find_next(state)
