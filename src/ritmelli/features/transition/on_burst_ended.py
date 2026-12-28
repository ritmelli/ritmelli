from dataclasses import replace

from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.transition.ops.find_next import find_next, first
from ritmelli.features.transition.ops.possible import possible
from ritmelli.features.transition.state import BurstEnded, TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(BurstEnded)
def burst_ended(state: State, event: BurstEnded, /) -> Outcome[Result]:
    transition, head = state[TransitionState], first(state)
    if event.first != head:
        if event.first is None:
            return Outcome(state)
        qid, ref = event.first
        if head != (qid, video_of(state, ref)):
            return Outcome(state)
    ended = state.put(replace(transition, burst=None))
    if transition.burst != "changed" or possible(state) is None:
        return Outcome(ended)
    if not head or head[0] == transition.qid:
        return Outcome(ended)
    return find_next(ended)
