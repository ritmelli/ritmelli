"""Remove: the entry leaves the queue and the built order of shuffle. A similar entry of
autoplay that a person removed does not come back in this session, and autoplay fills
its place again. An entry that already left refuses. See
`server.py:1358-1365` of `v0.7.0` and `automatico.py:71-74` of `v0.7.0`.
"""

from dataclasses import dataclass, replace

from ritmelli.features.autoplay.ops.ask_album_tracks import ask_album_tracks
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.ops.refuse import refuse_with_songs
from ritmelli.features.autoplay.state import SimilarAsked, TempoAsked
from ritmelli.features.queue.ops.next_changed import next_changed
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command


@command(roles={Role.PC, Role.PHONE, Role.REMOTE}, example={"qid": "q1"})
@dataclass(frozen=True)
class Remove(Command):
    """qid is the entry of the queue."""

    qid: str

    def apply(self, state: State, /) -> Outcome[Result]:
        queue = state[QueueState]
        gone = tuple(item for item in queue.items if item.qid == self.qid)
        if not gone:
            return Outcome(state, rejected=Rejected("queue.gone"))
        items = tuple(item for item in queue.items if item.qid != self.qid)
        order = tuple(qid for qid in queue.built_order if qid != self.qid)
        kept = state.put(replace(queue, items=items, built_order=order))
        left = order_by_tempo(refuse_with_songs(kept, gone))
        asked = SimilarAsked() if gone[0].similar else TempoAsked()
        events = (asked, *next_changed(state, left.state), *ask_album_tracks(left))
        return Outcome(left.state, events=events)
