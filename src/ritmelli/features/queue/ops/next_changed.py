from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import State


def _first(state: State, /) -> tuple[tuple[str, bool], ...]:
    return tuple((entry.qid, entry.similar) for entry in state[QueueState].items[:1])


def next_changed(before: State, after: State, /) -> tuple[NextChanged, ...]:
    return () if _first(before) == _first(after) else (NextChanged(),)
