from collections.abc import Callable
from dataclasses import replace

from ritmelli.features.queue.state import QueueState, Waiting
from ritmelli.kernel import State


class TryingSimilar(Waiting):
    """Keep edits to the original history while a recommendation loads."""

    def __init__(self, held: Waiting, before: QueueState):
        super().__init__(held.track, held.seconds, entry=held.entry)
        self.before = before

    def __eq__(self, other: object) -> bool:
        return isinstance(other, TryingSimilar) and vars(self) == vars(other)

    def edited(self, state: State, edit: Callable[[State], State]) -> State:
        waiting = Waiting(self.track, self.seconds, entry=self.entry)
        live = edit(state.put(replace(state[QueueState], waiting=waiting)))
        queue = live[QueueState]
        assert queue.waiting is not None
        saved = edit(State().put(self.before))[QueueState]
        held = type(self)(queue.waiting, saved)
        return live.put(replace(queue, waiting=held))
