"""Keep the report the person read, to leave the PC with what they wrote. It works with
the error reports off too, since the person asks for this one. The reply says that the
report is kept, not that it left."""

from dataclasses import dataclass

from ritmelli.kernel import Command, Role, command


@command(roles={Role.PC}, example=None)
@dataclass(frozen=True)
class SendReport(Command):
    """id is the one draft_report gave.
    said is what the person wrote, empty when they wrote nothing."""

    id: str
    said: str = ""
