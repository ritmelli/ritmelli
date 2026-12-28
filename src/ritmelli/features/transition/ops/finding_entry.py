from dataclasses import replace

from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State


def finding_entry(state: State, /, *, anywhere: bool = False) -> Entry | None:
    qid, items = state[TransitionState].qid, state[QueueState].items
    entries = items if anywhere else items[:1]
    return next((entry for entry in entries if entry.qid == qid), None)


def after_replacement(before: State, after: State, /) -> State:
    old = finding_entry(before, anywhere=True)
    if old == finding_entry(after, anywhere=True):
        return after
    return after.put(replace(after[TransitionState], qid=None, burst=None))
