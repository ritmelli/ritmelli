from dataclasses import replace

from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.features.transition.tuning import TRY_AGAIN_AFTER
from ritmelli.kernel import State
from ritmelli.ports.clock.effects import Wait


def finding_entry(state: State, /, *, anywhere: bool = False) -> Entry | None:
    qid, items = state[TransitionState].qid, state[QueueState].items
    entries = items if anywhere else items[:1]
    return next((entry for entry in entries if entry.qid == qid), None)


def after_replacement(before: State, after: State, /) -> State:
    if finding_entry(before, anywhere=True) == finding_entry(after, anywhere=True):
        return after
    return after.put(replace(after[TransitionState], qid=None, burst=None))


def try_again(state: State, /) -> tuple[Wait, ...]:
    transition, on_air = state[TransitionState], positioned(state)
    entry = finding_entry(state, anywhere=transition.stage != "planning")
    if on_air is None or entry is None:
        return ()
    if transition.burst == "changed" and (entry.pinned or not entry.similar):
        return ()
    lane = f"transition.again:{on_air.ref} {entry.qid} {entry.ref}"
    return (Wait(TRY_AGAIN_AFTER, lane=lane),)
