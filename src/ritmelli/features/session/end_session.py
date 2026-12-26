"""End the session at once. The music goes on, back at its own volume. It never refuses:
with no session on, it answers ok too."""

from dataclasses import dataclass, replace

from ritmelli.audio.effects import ShareRawVoice
from ritmelli.features.session.ops.unducked import unducked
from ritmelli.features.session.state import SessionState
from ritmelli.kernel import Command, Outcome, Result, Role, State, command
from ritmelli.ports.session.effects import CloseSession


@command(roles={Role.PC, Role.PHONE}, example={})
@dataclass(frozen=True)
class EndSession(Command):
    def apply(self, state: State, /) -> Outcome[Result]:
        left = state.put(replace(state[SessionState], current=None))
        return unducked(left, ShareRawVoice(False), CloseSession(lane="session.link"))
