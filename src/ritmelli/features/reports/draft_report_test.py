import pytest

from ritmelli.features.mix.state import MixState
from ritmelli.features.reports.draft_report import DraftReport
from ritmelli.kernel import Outcome, State
from ritmelli.ports.reports.effects import FreezeReport
from ritmelli.testing import run

QUIET = State().put(MixState(volume=0.3))


@pytest.mark.parametrize("start", [State(), QUIET])
def test_the_reply_waits_for_the_report_to_freeze(start: State) -> None:
    assert run(start, DraftReport()) == Outcome(start, reply_on=FreezeReport())
