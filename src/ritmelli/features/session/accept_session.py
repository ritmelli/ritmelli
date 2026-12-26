"""Join the session on the screen, and leave the one that is on. It refuses when the
screen has no offer, or one of another invite or with no place yet."""

from dataclasses import dataclass, replace

from ritmelli.audio.effects import ShareRawVoice
from ritmelli.features.session.ops.unducked import unducked
from ritmelli.features.session.state import Current, Offer, SessionState
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command
from ritmelli.ports.session.effects import OpenSession


@command(
    roles={Role.PC}, example={"invite": "saturday-0123456789abcdef", "voice": False}
)
@dataclass(frozen=True)
class AcceptSession(Command):
    """invite is the one of the offer the person read.
    voice is true to send the microphone too, without the music. A version that cannot
    send it joins with the voice off."""

    invite: str
    voice: bool

    def apply(self, state: State, /) -> Outcome[Result]:
        asking = state[SessionState]
        match asking.offer:
            case Offer(invite=self.invite, place=str(place)):
                voice = self.voice and asking.voice_ready
            case _:
                return Outcome(state, rejected=Rejected("session.offer_changed"))
        current = Current(place, "connecting", voice)
        joined = state.put(replace(asking, offer=None, current=current, ended=None))
        link = OpenSession(self.invite, voice, lane="session.link")
        effects = ShareRawVoice(False), link
        if asking.current is None:
            return Outcome(joined, effects=effects)
        return unducked(joined, *effects)
