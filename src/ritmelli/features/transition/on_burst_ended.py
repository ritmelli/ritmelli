from dataclasses import replace

from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.possible import possible
from ritmelli.features.transition.state import BurstEnded, TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(BurstEnded)
def burst_ended(state: State, event: BurstEnded, /) -> Outcome[Result]:
    transition, queue = state[TransitionState], state[QueueState]
    if event.queue is not queue:
        return Outcome(state, events=(BurstEnded(event.of, queue),))
    ended = state.put(replace(transition, burst=None))
    if transition.burst != "changed" or possible(state) is None:
        return Outcome(ended)
    if not queue.items or queue.items[0].qid == transition.qid:
        return Outcome(ended)
    return find_next(ended)
