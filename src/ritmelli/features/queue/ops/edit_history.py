from collections.abc import Callable
from dataclasses import replace
from typing import Final, Self

from ritmelli.features.queue.state import QueueState, Waiting
from ritmelli.kernel import State

type Ahead = frozenset[str]
type Order = tuple[str, ...]


class TryingSimilar(Waiting):
    """Queue IDs ahead of the trial in the visible and built orders can differ."""

    def __init__(self, held: Waiting, before: QueueState, ahead: Ahead, built: Ahead):
        super().__init__(held.track, held.seconds, entry=held.entry)
        self.before: Final = before
        self.ahead: Final = ahead
        self.built: Final = built

    def __eq__(self, other: object) -> bool:
        return isinstance(other, TryingSimilar) and vars(self) == vars(other)

    def ordered(self, ahead: Ahead, built: Ahead) -> Self:
        return type(self)(self, self.before, ahead, built)

    def edited(self, state: State, edit: Callable[[State], State]) -> State:
        waiting = Waiting(self.track, self.seconds, entry=self.entry)
        live = edit(state.put(replace(state[QueueState], waiting=waiting)))
        queue = live[QueueState]
        assert queue.waiting is not None
        saved = edit(State().put(self.before))[QueueState]
        held = type(self)(queue.waiting, saved, self.ahead, self.built)
        return live.put(replace(queue, waiting=held))


def pinned_prefix(queue: QueueState) -> int:
    wait = queue.waiting
    if isinstance(wait, TryingSimilar) and wait.entry and wait.entry.pinned:
        return sum(e.qid in wait.ahead for e in queue.items)
    return 0


def in_tempo(queue: QueueState, order: Order, kept: Order) -> QueueState:
    held = queue.waiting
    if isinstance(held, TryingSimilar) and held.entry:
        ahead = held.ahead.intersection(e.qid for e in queue.items)
        built = held.built.intersection(kept)
        if not held.entry.pinned and ahead.issuperset(kept):
            built = ahead
        held = held.ordered(ahead, built)
    elif isinstance(held, TryingSimilar):
        held = held.ordered(frozenset(), frozenset())
    return replace(queue, built_order=order, waiting=held)
