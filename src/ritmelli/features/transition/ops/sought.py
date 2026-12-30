from dataclasses import replace

from ritmelli.audio.effects import DropTransition, SeekDeck
from ritmelli.features.transition.ops.prepared import prepared
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State


def sought(state: State, seek: SeekDeck, /) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage in ("idle", "overlap"):
        return Outcome(state, effects=(seek,))
    left = replace(transition, stage="idle", qid=None, burst=None)
    drop = (DropTransition(),) if prepared(state) else ()
    return Outcome(state.put(left), effects=(*drop, seek))
