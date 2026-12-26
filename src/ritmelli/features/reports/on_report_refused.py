from ritmelli.kernel import Outcome, Rejected, Result, State, on
from ritmelli.ports.reports.effects import FreezeReport, ReportRefused


@on(ReportRefused)
def report_refused(state: State, event: ReportRefused, /) -> Outcome[Result]:
    asked = "draft_report" if isinstance(event.of, FreezeReport) else "send_report"
    return Outcome(state, rejected=Rejected(f"{asked}.{event.reason}"))
