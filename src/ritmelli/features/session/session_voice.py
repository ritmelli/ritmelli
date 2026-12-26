"""Send the microphone, without the music, to the session that is on, or stop it. It
refuses with no session on, and refuses to send in a version that cannot."""

from dataclasses import dataclass, replace

from ritmelli.features.session.state import SessionState
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command
from ritmelli.ports.session.effects import SetSessionVoice


@command(roles={Role.PC}, example={"on": False})
@dataclass(frozen=True)
class SessionVoice(Command):
    """on is true to send the microphone, false to stop it."""

    on: bool

    def apply(self, state: State, /) -> Outcome[Result]:
        now = state[SessionState]
        if now.current is None:
            return Outcome(state, rejected=Rejected("session.not_on"))
        if self.on and not now.voice_ready:
            return Outcome(state, rejected=Rejected("session.no_voice"))
        turned = replace(now, current=replace(now.current, voice=self.on))
        return Outcome(state.put(turned), effects=(SetSessionVoice(self.on),))
