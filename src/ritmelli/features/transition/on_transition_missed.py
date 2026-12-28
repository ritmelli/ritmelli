from dataclasses import replace

from ritmelli.audio.effects import TransitionMissed
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(TransitionMissed)
def transition_missed(state: State, event: TransitionMissed, /) -> Outcome[Result]:
    transition = state[TransitionState]
    match transition.armed:
        case Armed(entry=entry) if entry.qid == event.of.qid:
            left = replace(transition, armed=None)
        case _:
            return Outcome(state)
    if transition.stage != "armed":
        return Outcome(state.put(left))
    if transition.qid is None:
        return Outcome(state.put(replace(left, coming=None, stage="due")))
    return Outcome(state.put(replace(left, coming=None, stage="idle", qid=None)))
