from ritmelli.audio.effects import DropTransition
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State


def prepared(state: State, /) -> bool:
    return state[TransitionState].stage in ("planning", "armed")


def drop_if_prepared(state: State, /) -> tuple[DropTransition, ...]:
    return (DropTransition(),) if prepared(state) else ()
