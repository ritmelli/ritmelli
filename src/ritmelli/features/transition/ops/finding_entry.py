from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State


def finding_entry(state: State, /) -> Entry | None:
    transition, items = state[TransitionState], state[QueueState].items
    if transition.stage != "finding" or not items or items[0].qid != transition.qid:
        return None
    return items[0]
