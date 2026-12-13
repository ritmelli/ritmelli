"""Clear: the queue and the built order of shuffle empty. The similar entries of
autoplay that were in it do not come back in this session, and autoplay fills its room
again. See `server.py:1402-1406` of `v0.7.0`. With keep_similar, only the entries a
person chose leave: the similar entries stay in the queue and in the built order, and
none of them is refused.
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
    """keep_similar keeps the similar entries of autoplay in the queue."""

    keep_similar: bool = False

    def apply(self, state: State, /) -> Outcome[Result]:
        queue = state[QueueState]
        kept = tuple(item for item in queue.items if self.keep_similar and item.similar)
        qids = {item.qid for item in kept}
        order = tuple(qid for qid in queue.built_order if qid in qids)
        cleared = state.put(replace(queue, items=kept, built_order=order))
        left = cleared if self.keep_similar else refuse_with_songs(cleared, queue.items)
        events = (SimilarAsked(), *next_changed(state, left))
        return Outcome(left, events=events)
