from ritmelli.features.reports.on_report_frozen import Drafted, report_frozen
from ritmelli.kernel import Outcome, State
from ritmelli.ports.reports.effects import FreezeReport, ReportFrozen


def test_the_reply_holds_the_id_and_the_json_that_would_leave() -> None:
    frozen = ReportFrozen(FreezeReport(), "a1b2", '{"format": 1}')
    drafted = Drafted(id="a1b2", text='{"format": 1}')
    assert report_frozen(State(), frozen) == Outcome(State(), result=drafted)
