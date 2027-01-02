from collections.abc import Callable
from functools import partial

import pytest

from ritmelli.kernel import Effect, Emit, Event
from ritmelli.ports.reports import run
from ritmelli.ports.reports.effects import (
    FreezeReport,
    KeepReport,
    ReadReports,
    ReportRefused,
    ReportsRead,
    TakeBackCode,
)


def answer[E: Effect](executor: Callable[[E, Emit], None], sent: E) -> Event:
    events: list[Event] = []
    executor(sent, events.append)
    [event] = events
    assert vars(event)["of"] is sent
    return event


def test_while_no_report_leaves_the_pc_a_freeze_and_a_keep_are_closed() -> None:
    freeze, keep = FreezeReport(), KeepReport("a1b2", "the music stopped")
    assert answer(run.freeze_report, freeze) == ReportRefused(freeze, "closed")
    assert answer(run.keep_report, keep) == ReportRefused(keep, "closed")


def test_while_no_report_leaves_the_pc_the_list_is_empty() -> None:
    read = ReadReports()
    assert answer(run.read_reports, read) == ReportsRead(read, ())


def test_the_code_is_taken_back_by_the_sender_of_this_run_and_with_none_by_nobody(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events, asked = list[Event](), list[str]()
    for sender in ([], [partial(asked.append, "sender")]):
        assert asked == []
        monkeypatch.setattr(run, "taking_back", sender)
        run.take_back_code(TakeBackCode(), events.append)
    assert (events, asked) == ([], ["sender"])
