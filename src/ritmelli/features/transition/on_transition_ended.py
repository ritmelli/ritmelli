from dataclasses import replace

from ritmelli.audio.effects import TransitionEnded
from ritmelli.features.playback.ops.anchored import anchored
from ritmelli.features.queue.state import Entry
from ritmelli.features.transition.ops.possible import possible
from ritmelli.features.transition.ops.upcoming import wait_for_mark
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(TransitionEnded)
def transition_ended(state: State, event: TransitionEnded, /) -> Outcome[Result]:
    transition = state[TransitionState]
    match transition:
        case TransitionState(armed=Armed(entry=Entry(qid=event.of.qid))):
            if transition.stage != "overlap":
                return Outcome(state.put(replace(transition, armed=None)))
        case _:
            return Outcome(state)
    if event.whole:
        state = anchored(state, event.frame, event.seconds)
    left = TransitionState(done=transition.done, passed=transition.passed)
    mark = possible(state)
    if mark is None:
        return Outcome(state.put(left))
    return wait_for_mark(state.put(left), mark)
