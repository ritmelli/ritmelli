from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State


def prepared(state: State, /) -> bool:
    return state[TransitionState].stage in ("planning", "armed")
