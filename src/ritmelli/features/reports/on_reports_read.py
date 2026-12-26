from dataclasses import dataclass

from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.reports.effects import ListedReport, ReportsRead


@dataclass(frozen=True)
class Listed(Result):
    reports: tuple[ListedReport, ...]


@on(ReportsRead)
def reports_read(state: State, event: ReportsRead, /) -> Outcome[Listed]:
    return Outcome(state, result=Listed(event.reports))
