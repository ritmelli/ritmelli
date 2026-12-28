from dataclasses import replace

from ritmelli.audio.effects import ArmTransition, DropTransition, TransitionPlanned
from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(TransitionPlanned)
def transition_planned(state: State, event: TransitionPlanned, /) -> Outcome[Result]:
    transition = state[TransitionState]
    match state[QueueState].items:
        case (Entry(qid=transition.qid) as entry, *_) if transition.stage == "planning":
            armed = Armed(entry, event.plan)
        case _:
            return Outcome(state, effects=(DropTransition(),))
    tag = event.of.load.tag
    if VIDEO_KEY.fullmatch(tag or "") and tag != video_of(
        state, entry.ref, entry.video
    ):
        return Outcome(state, effects=(DropTransition(),))
    kept = replace(transition, coming=event.plan, stage="armed", armed=armed)
    arm = ArmTransition(entry.qid, tag)
    return Outcome(state.put(kept), effects=(arm,))
