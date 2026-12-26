"""Take the offer of a session off the screen. The link still works until it expires."""

from dataclasses import dataclass

from ritmelli.kernel import Command, Role, command


@command(roles={Role.PC}, example=None)
@dataclass(frozen=True)
class DeclineSession(Command): ...
