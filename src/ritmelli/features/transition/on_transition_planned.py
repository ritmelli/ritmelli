from dataclasses import replace

from ritmelli.audio.effects import ArmTransition, DropTransition, TransitionPlanned
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(TransitionPlanned)
def transition_planned(state: State, event: TransitionPlanned, /) -> Outcome[Result]:
    transition = state[TransitionState]
    match state[QueueState].items:
        case (Entry(qid=transition.qid) as entry, *_) if transition.stage == "planning":
            if state[PlaybackState].starting:
                return Outcome(state)
            armed = Armed(entry, event.plan)
        case _:
            left = given_up(state, "planning").state
            return Outcome(left, effects=(DropTransition(),))
    kept = replace(transition, coming=event.plan, stage="armed", armed=armed)
    arm = ArmTransition(entry.qid, event.of.load.tag)
    return Outcome(state.put(kept), effects=(arm,))
