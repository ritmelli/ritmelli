import pytest

from ritmelli.features.reports.draft_report_test import QUIET
from ritmelli.features.reports.on_report_kept import report_kept
from ritmelli.kernel import Outcome, State
from ritmelli.ports.reports.effects import KeepReport, ReportKept


@pytest.mark.parametrize("start", [State(), QUIET])
def test_a_report_on_disk_is_an_ok_with_no_data(start: State) -> None:
    kept = ReportKept(KeepReport("a1b2", "the music stopped"))
    assert report_kept(start, kept) == Outcome(start)
