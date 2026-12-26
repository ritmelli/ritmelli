"""Join the session on the screen, and leave the one that is on. It refuses when the
offer on the screen is of another invite, or has no place yet."""

from dataclasses import dataclass

from ritmelli.kernel import Command, Role, command


@command(roles={Role.PC}, example=None)
@dataclass(frozen=True)
class AcceptSession(Command):
    """invite is the one of the offer the person read.
    voice is true to send the microphone too, without the music. A version that cannot
    send it joins with the voice off."""

    invite: str
    voice: bool
