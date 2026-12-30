"""A session link opened on this PC: look up its place and ask the person on the screen.
Nothing connects until the person accepts. It answers at once, and refuses when this
version does not open sessions yet or the text is not an invite. The link already on the
screen is looked up again only after a failure, and another one takes its place."""

import re
from dataclasses import dataclass, replace

from ritmelli.features.session.state import Offer, SessionState
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command
from ritmelli.ports.invite.effects import FindInvite

INVITE = re.compile(r"[A-Za-z0-9_-]{22,64}")


@command(roles={Role.PC}, example={"invite": "saturday-0123456789abcdef"})
@dataclass(frozen=True)
class OfferSession(Command):
    """invite is the text after ritmelli://session/ in the link."""

    invite: str

    def apply(self, state: State, /) -> Outcome[Result]:
        session = state[SessionState]
        if not session.ready:
            return Outcome(state, rejected=Rejected("session.not_ready"))
        if INVITE.fullmatch(self.invite) is None:
            return Outcome(state, rejected=Rejected("session.bad_invite"))
        match session.offer:
            case Offer(invite=self.invite, error=None):
                return Outcome(state)
            case _:
                offer = Offer(self.invite, lookup_id=session.next_lookup_id)
        offered = replace(
            session, offer=offer, ended=None, next_lookup_id=session.next_lookup_id + 1
        )
        find = FindInvite(self.invite, lane="session.offer")
        return Outcome(state.put(offered), effects=(find,))
