"""End the session at once. The music goes on, back at its own volume. It never refuses:
with no session on, it answers ok too."""

from dataclasses import dataclass

from ritmelli.kernel import Command, Role, command


@command(roles={Role.PC, Role.PHONE}, example=None)
@dataclass(frozen=True)
class EndSession(Command): ...
