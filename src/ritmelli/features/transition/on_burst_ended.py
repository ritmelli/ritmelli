from dataclasses import replace

from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.possible import possible
from ritmelli.features.transition.state import BurstEnded, TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(BurstEnded)
def burst_ended(state: State, event: BurstEnded, /) -> Outcome[Result]:
    transition, items = state[TransitionState], state[QueueState].items
    if event.first != tuple((e.qid, e.ref) for e in items[:1]):
        return Outcome(state)
    ended = state.put(replace(transition, burst=None))
    if transition.burst != "changed" or possible(state) is None:
        return Outcome(ended)
    if not items or items[0].qid == transition.qid:
        return Outcome(ended)
    return find_next(ended)
