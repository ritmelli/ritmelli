"""Keep the report the person read, to leave the PC with what they wrote. It works with
the error reports off too, since the person asks for this one. The reply says that the
report is kept, not that it left."""

from dataclasses import dataclass

from ritmelli.kernel import (
    Command,
    Constant,
    Outcome,
    Rejected,
    Result,
    Role,
    State,
    command,
)
from ritmelli.ports.reports.effects import KeepReport

LONGEST = Constant(
    1000, "characters", why="Room to say what went wrong in a report that stays small."
)


@command(roles={Role.PC}, example={"id": "a1b2", "said": "The music stopped."})
@dataclass(frozen=True)
class SendReport(Command):
    """id is the one draft_report gave.
    said is what the person wrote, up to 1,000 characters, empty when they wrote
    nothing."""

    id: str
    said: str = ""

    def apply(self, state: State, /) -> Outcome[Result]:
        if len(self.said) > LONGEST:
            return Outcome(state, rejected=Rejected("send_report.too_long"))
        return Outcome(state, reply_on=KeepReport(self.id, self.said))
