from dataclasses import replace

from ritmelli.audio.effects import DropTransition, SeekDeck
from ritmelli.features.transition.ops.prepared import prepared
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Effect, State


def no_burst(state: State, seek: SeekDeck, /) -> tuple[State, tuple[Effect, ...]]:
    mix = state[TransitionState]
    if mix.stage in ("idle", "overlap") and mix.burst is None:
        return state, (seek,)
    idle = replace(mix, stage="idle", qid=None, coming=None, burst=None)
    return state.put(idle), (DropTransition(), seek) if prepared(state) else (seek,)
