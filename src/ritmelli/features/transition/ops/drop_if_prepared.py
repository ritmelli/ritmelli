from ritmelli.audio.effects import DropTransition
from ritmelli.features.transition.ops.prepared import prepared
from ritmelli.kernel import Effect, State


def drop_if_prepared(state: State, /) -> tuple[Effect, ...]:
    return (DropTransition(),) if prepared(state) else ()
