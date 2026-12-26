from ritmelli.features.reports.on_reports_read import Listed, reports_read
from ritmelli.kernel import Outcome, State
from ritmelli.ports.reports.effects import ListedReport, ReadReports, ReportsRead


def test_the_reply_holds_the_reports_in_the_order_they_were_read() -> None:
    waits = ListedReport("b2", "2026-01-02T00:00:00+00:00", False, "{}")
    left = ListedReport("a1", "2026-01-01T00:00:00+00:00", True, "{}")
    read = ReportsRead(ReadReports(), (waits, left))
    assert reports_read(State(), read) == Outcome(
        State(), result=Listed(reports=(waits, left))
    )
