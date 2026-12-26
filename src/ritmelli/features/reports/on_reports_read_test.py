import pytest

from ritmelli.features.reports.draft_report_test import QUIET
from ritmelli.features.reports.on_reports_read import Listed, reports_read
from ritmelli.kernel import Outcome, State
from ritmelli.ports.reports.effects import ListedReport, ReadReports, ReportsRead

WAITS = ListedReport("b2", "2026-01-02T00:00:00+00:00", False, "{}")
LEFT = ListedReport("a1", "2026-01-01T00:00:00+00:00", True, "{}")


@pytest.mark.parametrize(
    ("start", "reports"),
    [(State(), (WAITS, LEFT)), (QUIET, ())],
)
def test_the_reply_holds_the_reports_in_the_order_they_were_read(
    start: State, reports: tuple[ListedReport, ...]
) -> None:
    read = ReportsRead(ReadReports(), reports)
    assert reports_read(start, read) == Outcome(start, result=Listed(reports=reports))
