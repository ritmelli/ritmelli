from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.tuning import TRY_AGAIN_AFTER
from ritmelli.kernel import State
from ritmelli.ports.clock.effects import Wait


def try_again(state: State, /) -> tuple[Wait, ...]:
    track, items = positioned(state), state[QueueState].items
    if track is None or not items:
        return ()
    first = items[0]
    lane = f"transition.again:{track.ref} {first.qid} {first.ref}"
    return (Wait(TRY_AGAIN_AFTER, lane=lane),)
