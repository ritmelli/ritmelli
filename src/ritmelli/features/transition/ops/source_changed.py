from dataclasses import replace

from ritmelli.features.queue.state import Entry
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State


def source_changed(state: State, old: Entry, ref: str, /) -> State:
    mix = state[TransitionState]
    if mix.qid != old.qid or old.ref == ref:
        return state
    stage = "due" if mix.stage == "finding" else mix.stage
    return state.put(replace(mix, stage=stage, qid=None))
