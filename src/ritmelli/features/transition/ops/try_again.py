from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.transition.ops.finding_entry import finding_entry
from ritmelli.features.transition.tuning import TRY_AGAIN_AFTER
from ritmelli.kernel import State
from ritmelli.ports.clock.effects import Wait


def try_again(state: State, /, unmoved: bool) -> tuple[Wait, ...]:
    on_air, entry = positioned(state), finding_entry(state, anywhere=True)
    if on_air is None:
        return ()
    if entry is None or (unmoved and entry.pinned):
        return ()
    lane = f"transition.again:{on_air.ref} {entry.qid} {entry.ref}"
    return (Wait(TRY_AGAIN_AFTER, lane=lane),)
