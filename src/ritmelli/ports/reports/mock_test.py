import json
from dataclasses import FrozenInstanceError

import pytest

from ritmelli.kernel import Event
from ritmelli.ports.reports import mock
from ritmelli.ports.reports.effects import (
    FreezeReport,
    KeepReport,
    ListedReport,
    ReadReports,
    ReportFrozen,
    ReportKept,
    ReportRefused,
    ReportsRead,
    TakeBackCode,
)
from ritmelli.ports.reports.run_test import answer


def froze() -> ReportFrozen:
    event = answer(mock.freeze_report, FreezeReport())
    assert isinstance(event, ReportFrozen)
    return event


def listed() -> tuple[ListedReport, ...]:
    event = answer(mock.read_reports, ReadReports())
    assert isinstance(event, ReportsRead)
    return event.reports


def test_the_mock_lists_the_report_it_froze_once_with_the_last_text_kept() -> None:
    frozen = froze()
    shown = json.loads(frozen.text)
    assert shown["id"] == frozen.id and shown["by_person"]
    assert listed() == ()
    for said in ("", "the music stopped"):
        keep = KeepReport(frozen.id, said)
        assert answer(mock.keep_report, keep) == ReportKept(keep)
    [report] = listed()
    assert (report.id, report.at, report.sent) == (frozen.id, mock.AT, False)
    assert json.loads(report.text) == {**shown, "said": "the music stopped"}


def test_the_mock_holds_only_the_last_report_it_froze() -> None:
    early = KeepReport(f"{0:032x}", "")
    assert answer(mock.keep_report, early) == ReportRefused(early, "gone")
    old, new = (KeepReport(froze().id, "") for _ in range(2))
    assert answer(mock.keep_report, old) == ReportRefused(old, "gone")
    assert answer(mock.keep_report, new) == ReportKept(new)
    assert [report.id for report in listed()] == [new.id]
    last = froze()
    assert mock.frozen == [last]
    assert len({old.id, new.id, last.id}) == 3


def test_a_listed_report_is_frozen() -> None:
    with pytest.raises(FrozenInstanceError):
        delattr(ListedReport("a1b2", mock.AT, False, "{}"), "sent")


def test_the_mock_keeps_each_code_taken_back_and_answers_nothing() -> None:
    events, taken_back = list[Event](), TakeBackCode()
    mock.take_back_code(taken_back, events.append)
    assert (events, mock.taken_back) == ([], [taken_back])
