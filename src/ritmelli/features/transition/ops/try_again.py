from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.tuning import TRY_AGAIN_AFTER
from ritmelli.kernel import State
from ritmelli.ports.clock.effects import Wait

REFUSED = "transition.refused:"


def try_again(state: State, /, refused: bool = False) -> tuple[Wait, ...]:
    on_air, first = positioned(state), state[QueueState].items[:1]
    if on_air is None:
        return ()
    if refused:
        first = tuple(each for each in first if each.similar and not each.pinned)
    prefix = REFUSED if refused else "transition.again:"
    lanes = (f"{prefix}{on_air.ref} {each.qid} {each.ref}" for each in first)
    return tuple(Wait(TRY_AGAIN_AFTER, lane=lane) for lane in lanes)
