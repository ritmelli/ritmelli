"""Send the microphone, without the music, to the session that is on, or stop it. It
refuses with no session on, and refuses to send in a version that cannot."""

from dataclasses import dataclass

from ritmelli.kernel import Command, Role, command


@command(roles={Role.PC}, example=None)
@dataclass(frozen=True)
class SessionVoice(Command):
    """on is true to send the microphone, false to stop it."""

    on: bool
