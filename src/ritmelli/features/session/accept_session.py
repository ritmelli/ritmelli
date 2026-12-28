"""Join only the lookup the person answered, once its invite has a place."""

from dataclasses import dataclass, replace

from ritmelli.features.session.ops.matching_offer import matching_offer
from ritmelli.features.session.ops.unducked import unducked
from ritmelli.features.session.state import Current, Offer, SessionState
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command
from ritmelli.ports.session.effects import OpenSession


@command(
    roles={Role.PC},
    example={"invite": "saturday-0123456789abcdef", "voice": False, "lookup_id": 1},
)
@dataclass(frozen=True)
class AcceptSession(Command):
    """invite and lookup_id come from the offer the person read.
    voice is true to send the microphone too, without the music. A version that cannot
    send it joins with the voice off."""

    invite: str
    voice: bool
    lookup_id: int = 0

    def apply(self, state: State, /) -> Outcome[Result]:
        asking = state[SessionState]
        match matching_offer(asking.offer, self.lookup_id):
            case Offer(invite=self.invite, place=str(place)):
                voice = self.voice and asking.voice_ready
            case _:
                return Outcome(state, rejected=Rejected("session.offer_changed"))
        current = Current(place, "connecting", voice)
        joined = state.put(replace(asking, offer=None, current=current, ended=None))
        link = OpenSession(self.invite, voice, lane="session.link")
        if asking.current is None:
            return Outcome(joined, effects=(link,))
        return unducked(joined, link)
