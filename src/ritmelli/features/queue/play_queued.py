"""Play queued: the entry leaves the queue and goes on the deck now, and the track that
leaves the deck goes to the history. The reply waits for the deck to start and gives the
track that plays. An entry that already left refuses, as any does once the app is
closing, and a broken one leaves the queue.
See `comandos.py:195-207` of `v0.7.0` and `server.py:2136-2141` of `v0.7.0`.
"""

from dataclasses import dataclass

from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.queue.ops.went_ahead import went_ahead
from ritmelli.features.queue.skip import Skip
from ritmelli.kernel import Command, Outcome, Rejected, Role, State, command


@command(roles={Role.PC, Role.PHONE, Role.REMOTE}, example={"qid": "q1"})
@dataclass(frozen=True)
class PlayQueued(Command):
    """qid is the entry of the queue."""

    TIMEOUT = Skip.TIMEOUT

    qid: str

    def apply(self, state: State, /) -> Outcome[NowPlaying]:
        played = went_ahead(state, qid=self.qid)
        if played is None:
            return Outcome(state, rejected=Rejected("queue.gone"))
        return played
