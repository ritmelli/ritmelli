"""Take the offer of a session off the screen. The link still works until it expires."""

from dataclasses import dataclass, replace

from ritmelli.features.session.state import SessionState
from ritmelli.kernel import Command, Outcome, Result, Role, State, command


@command(roles={Role.PC}, example={})
@dataclass(frozen=True)
class DeclineSession(Command):
    lookup_id: int = 0

    def apply(self, state: State, /) -> Outcome[Result]:
        return Outcome(state.put(replace(state[SessionState], offer=None)))
