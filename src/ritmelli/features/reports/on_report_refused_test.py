from typing import get_args

import pytest

from ritmelli.features.reports.draft_report_test import QUIET
from ritmelli.features.reports.on_report_refused import report_refused
from ritmelli.kernel import Outcome, Rejected, State, message
from ritmelli.ports.reports.effects import (
    FreezeReport,
    KeepReport,
    RefusedReason,
    ReportRefused,
)


@pytest.mark.parametrize("start", [State(), QUIET])
@pytest.mark.parametrize(
    ("of", "asked", "reasons"),
    [
        (FreezeReport(), "draft_report", ("closed", "unsaved")),
        (
            KeepReport("a1b2", "the music stopped"),
            "send_report",
            get_args(RefusedReason),
        ),
        (KeepReport("a1b2", ""), "send_report", get_args(RefusedReason)),
    ],
)
def test_each_reason_is_a_refusal_of_its_command_with_a_text_and_nothing_written(
    start: State,
    of: FreezeReport | KeepReport,
    asked: str,
    reasons: tuple[RefusedReason, ...],
) -> None:
    for reason in reasons:
        refused = Rejected(f"{asked}.{reason}")
        assert report_refused(start, ReportRefused(of, reason)) == Outcome(
            start, rejected=refused
        )
        assert message(report_refused.__module__, refused.key).text
