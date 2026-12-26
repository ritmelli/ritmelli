"""End the session at once. The music goes on, back at its own volume. It never refuses:
with no session on, it answers ok too."""

from dataclasses import dataclass, replace

from ritmelli.audio.effects import DuckMusic
from ritmelli.features.mix.ops.ducked import ducked
from ritmelli.features.session.state import SessionState
from ritmelli.kernel import Command, Outcome, Result, Role, State, command
from ritmelli.ports.session.effects import CloseSession

OFF = 0


@command(roles={Role.PC, Role.PHONE}, example={})
@dataclass(frozen=True)
class EndSession(Command):
    def apply(self, state: State, /) -> Outcome[Result]:
        left = state.put(replace(state[SessionState], current=None))
        return Outcome(
            ducked(left, OFF, OFF),
            effects=(CloseSession(lane="session.link"), DuckMusic(0.0, 0)),
        )
