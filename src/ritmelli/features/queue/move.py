"""Move: the entry goes to a new place in the queue. With shuffle on, the built order
of the entries a person put stays as it was. A similar entry of autoplay that a person
moved is pinned: autoplay leaves it where it was put. An entry that already left
refuses. See `server.py:1408-1426` of `v0.7.0` and `server.py:2125-2134` of `v0.7.0`.
"""

from dataclasses import dataclass, replace

from ritmelli.features.autoplay.ops.ask_album_tracks import ask_album_tracks
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.queue.ops.edit_history import TryingSimilar
from ritmelli.features.queue.ops.next_changed import next_changed
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command


@command(roles={Role.PC, Role.PHONE, Role.REMOTE}, example={"qid": "q1", "to": 0})
@dataclass(frozen=True)
class Move(Command):
    """qid is the entry of the queue. to is its new place, from 0, and past either end
    it is that end."""

    qid: str
    to: int

    def apply(self, state: State, /) -> Outcome[Result]:
        queue = state[QueueState]
        found = [item for item in queue.items if item.qid == self.qid]
        if not found:
            return Outcome(state, rejected=Rejected("queue.gone"))
        entry = found[0]
        if entry.similar:
            entry = replace(entry, pinned=True)
        items = [item for item in queue.items if item.qid != self.qid]
        items.insert(max(0, min(self.to, len(items))), entry)
        held = queue.waiting
        if isinstance(held, TryingSimilar):
            ahead = held.ahead - {self.qid}
            if items.index(entry) <= sum(item.qid in ahead for item in items):
                ahead |= {self.qid}
            queue = replace(queue, waiting=held.ordered(ahead, held.built))
        moved = order_by_tempo(state.put(replace(queue, items=tuple(items))))
        events = (*next_changed(state, moved.state), TempoAsked())
        return Outcome(moved.state, events=(*events, *ask_album_tracks(moved)))
