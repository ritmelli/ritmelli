from dataclasses import replace

from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.tuning import TRY_AGAIN_AFTER
from ritmelli.kernel import State
from ritmelli.ports.clock.effects import Wait


def try_again(state: State, /) -> tuple[Wait, ...]:
    on_air, first = positioned(state), state[QueueState].items[:1]
    if on_air is None:
        return ()
    lanes = (f"transition.again:{on_air.ref} {each.qid} {each.ref}" for each in first)
    return tuple(Wait(TRY_AGAIN_AFTER, lane=lane) for lane in lanes)


def again_unless_moved(state: State, /) -> tuple[Wait, ...]:
    first = state[QueueState].items[:1]
    unmoved = any(each.similar and not each.pinned for each in first)
    waits = try_again(state) if unmoved else ()
    return tuple(replace(each, lane=f"{each.lane} unmoved") for each in waits)
