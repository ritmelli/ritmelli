"""List the last reports that left the PC and the ones still waiting to leave. The reply
holds them in `reports`, each with its `id`, `at`, when it was kept or left, `sent`,
whether it left, and `text`, its JSON."""

from dataclasses import dataclass

from ritmelli.features.reports.on_reports_read import Listed
from ritmelli.kernel import Command, Outcome, Role, State, command
from ritmelli.ports.reports.effects import ReadReports


@command(roles={Role.PC}, example={})
@dataclass(frozen=True)
class ListReports(Command):
    def apply(self, state: State, /) -> Outcome[Listed]:
        return Outcome(state, reply_on=ReadReports())
