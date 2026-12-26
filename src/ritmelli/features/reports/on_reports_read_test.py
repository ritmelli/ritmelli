import pytest

from ritmelli.features.reports.draft_report_test import QUIET
from ritmelli.features.reports.on_report_frozen_test import LONG_REPORT, REPORT
from ritmelli.features.reports.on_reports_read import Listed, reports_read
from ritmelli.kernel import Outcome, State
from ritmelli.ports.reports.effects import ListedReport, ReadReports, ReportsRead

WAITS = ListedReport("b2", "2026-01-02T00:00:00+00:00", False, "{}")
HELD = ListedReport("b3", "2026-01-02T00:00:00+00:00", False, REPORT)
LEFT = ListedReport("a1", "2026-01-01T00:00:00+00:00", True, "{}")
LAST = ListedReport("C3", "2026-01-03T14:05:09+00:00", True, LONG_REPORT)


@pytest.mark.parametrize(
    ("start", "reports"),
    [
        (State(), (WAITS, LEFT)),
        (QUIET, ()),
        (QUIET, (HELD,)),
        (QUIET, (LEFT, WAITS, LAST) * 20),
    ],
)
def test_the_reply_holds_the_reports_in_the_order_they_were_read(
    start: State, reports: tuple[ListedReport, ...]
) -> None:
    read = ReportsRead(ReadReports(), reports)
    assert reports_read(start, read) == Outcome(start, result=Listed(reports=reports))
