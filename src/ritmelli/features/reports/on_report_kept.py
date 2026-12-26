from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.reports.effects import ReportKept


@on(ReportKept)
def report_kept(state: State, _event: ReportKept, /) -> Outcome[Result]:
    return Outcome(state)
