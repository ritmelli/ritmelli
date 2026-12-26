import json

import pytest

from ritmelli.features.reports.draft_report_test import QUIET
from ritmelli.features.reports.on_report_frozen import Drafted, report_frozen
from ritmelli.kernel import Outcome, State
from ritmelli.ports.reports.effects import FreezeReport, ReportFrozen

REPORT = '{"at": "2026-01-01T00:00Z", "opened": {"type": "KeyError", "é": "Ç 😀"}}\n'
LONG_REPORT = json.dumps([REPORT] * 1000, ensure_ascii=False)


@pytest.mark.parametrize(
    ("start", "id", "text"),
    [
        (State(), "a1b2", '{"format": 1}'),
        (QUIET, "C3d4", REPORT),
        pytest.param(QUIET, "C3d4", LONG_REPORT, id="long"),
    ],
)
def test_the_reply_holds_the_id_and_the_json_that_would_leave(
    start: State, id: str, text: str
) -> None:
    frozen = ReportFrozen(FreezeReport(), id, text)
    drafted = Drafted(id=id, text=text)
    assert report_frozen(start, frozen) == Outcome(start, result=drafted)
