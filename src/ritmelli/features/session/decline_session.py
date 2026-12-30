"""Take the offer of a session off the screen. The link still works until it expires."""

from dataclasses import dataclass, replace

from ritmelli.features.session.ops.matching_offer import matching_offer
from ritmelli.features.session.state import SessionState
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command


@command(roles={Role.PC}, example={"lookup_id": 1})
@dataclass(frozen=True)
class DeclineSession(Command):
    lookup_id: int = 0

    def apply(self, state: State, /) -> Outcome[Result]:
        offered = state[SessionState]
        if matching_offer(offered.offer, self.lookup_id) is None:
            return Outcome(state, rejected=Rejected("session.offer_changed"))
        return Outcome(state.put(replace(offered, offer=None)))
