from dataclasses import dataclass

from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.reports.effects import ReportFrozen


@dataclass(frozen=True)
class Drafted(Result):
    id: str
    text: str


@on(ReportFrozen)
def report_frozen(state: State, event: ReportFrozen, /) -> Outcome[Drafted]:
    return Outcome(state, result=Drafted(event.id, event.text))
