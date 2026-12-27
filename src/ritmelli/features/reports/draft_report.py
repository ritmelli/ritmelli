"""Freeze a report of the app as it is now, for the person to read first. Nothing leaves
the PC here. The reply holds its `id` and its `text`, the JSON that would leave."""

from dataclasses import dataclass

from ritmelli.features.reports.on_report_frozen import Drafted
from ritmelli.kernel import Command, Outcome, Role, State, command
from ritmelli.ports.reports.effects import FreezeReport


@command(roles={Role.PC}, example={})
@dataclass(frozen=True)
class DraftReport(Command):
    def apply(self, state: State, /) -> Outcome[Drafted]:
        return Outcome(state, reply_on=FreezeReport())
