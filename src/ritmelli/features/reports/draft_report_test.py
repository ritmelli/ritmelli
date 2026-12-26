from ritmelli.features.reports.draft_report import DraftReport
from ritmelli.kernel import Outcome, State
from ritmelli.ports.reports.effects import FreezeReport
from ritmelli.testing import run


def test_the_reply_waits_for_the_report_to_freeze() -> None:
    assert run(State(), DraftReport()) == Outcome(State(), reply_on=FreezeReport())
