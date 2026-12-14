"""Clear: the queue and the built order of shuffle empty. The similar entries of
autoplay that were in it do not come back in this session, and autoplay fills its room
again. See `server.py:1402-1406` of `v0.7.0`.
"""

from dataclasses import dataclass, replace

from ritmelli.features.autoplay.ops.refuse import refuse_with_songs
from ritmelli.features.autoplay.state import SimilarAsked
from ritmelli.features.queue.ops.next_changed import next_changed
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Command, Outcome, Result, Role, State, command


@command(roles={Role.PC, Role.PHONE}, example={})
@dataclass(frozen=True)
class Clear(Command):
    """keep_similar is not read yet: the clear empties every entry either way."""

    keep_similar: bool = False

    def apply(self, state: State, /) -> Outcome[Result]:
        queue = state[QueueState]
        emptied = state.put(replace(queue, items=(), built_order=()))
        left = refuse_with_songs(emptied, queue.items)
        events = (SimilarAsked(), *next_changed(state, left))
        return Outcome(left, events=events)
