from ritmelli.features.reports.list_reports import ListReports
from ritmelli.kernel import Outcome, State
from ritmelli.ports.reports.effects import ReadReports
from ritmelli.testing import run


def test_the_reply_waits_for_the_reports_to_be_read() -> None:
    assert run(State(), ListReports()) == Outcome(State(), reply_on=ReadReports())
