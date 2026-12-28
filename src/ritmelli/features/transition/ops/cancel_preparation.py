from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.transition.ops.prepared import prepared
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Effect, State


def cancel_preparation(
    state: State, /, *effects: Effect
) -> tuple[State, tuple[Effect, ...]]:
    mix = state[TransitionState]
    if mix.stage == "overlap" or mix == TransitionState():
        return state, effects
    armed = mix.armed if positioned(state) is not None else None
    idle = replace(mix, stage="idle", qid=None, coming=None, armed=armed)
    drop = (DropTransition(),) if prepared(state) else ()
    if mix.stage == "finding":
        drop = (DropTransition(lane="transition.next"),)
    return state.put(idle), (*drop, *effects)
