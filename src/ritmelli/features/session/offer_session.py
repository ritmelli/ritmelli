"""A session link opened on this PC: look up its place and ask the person on the screen.
Nothing connects until the person accepts. It answers at once, and refuses when this
version does not open sessions yet or the text is not an invite."""

from dataclasses import dataclass

from ritmelli.kernel import Command, Role, command


@command(roles={Role.PC}, example=None)
@dataclass(frozen=True)
class OfferSession(Command):
    """invite is the text after ritmelli://session/ in the link."""

    invite: str
