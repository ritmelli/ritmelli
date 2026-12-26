import pytest

from ritmelli.features.reports.draft_report_test import QUIET
from ritmelli.features.reports.list_reports import ListReports
from ritmelli.kernel import Outcome, State
from ritmelli.ports.reports.effects import ReadReports
from ritmelli.testing import run


@pytest.mark.parametrize("start", [State(), QUIET])
def test_the_reply_waits_for_the_reports_to_be_read(start: State) -> None:
    assert run(start, ListReports()) == Outcome(start, reply_on=ReadReports())
