from ritmelli.features.reports.draft_report_test import QUIET
from ritmelli.features.reports.send_report import LONGEST, SendReport
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.ports.reports.effects import KeepReport
from ritmelli.testing import run


def test_the_reply_waits_for_that_report_to_be_kept_with_the_text_as_written() -> None:
    said = f" {'é' * (int(LONGEST) - 2)}\n"
    assert run(State(), SendReport("a1b2", said)) == Outcome(
        State(), reply_on=KeepReport("a1b2", said)
    )


def test_a_text_past_the_longest_is_refused_with_no_copy_of_it() -> None:
    said = "é" * 1001
    assert run(State(), SendReport("a1b2", said)) == Outcome(
        State(), rejected=Rejected("send_report.too_long")
    )
    assert run(State(), SendReport("a1b2", said[:-1])) == Outcome(
        State(), reply_on=KeepReport("a1b2", said[:-1])
    )


def test_a_text_kept_refused_or_left_empty_changes_nothing_of_the_app() -> None:
    said = "A Música  PAROU às 10h <b>😀</b>."
    assert run(QUIET, SendReport("C3d4", said)) == Outcome(
        QUIET, reply_on=KeepReport("C3d4", said)
    )
    assert run(QUIET, SendReport("C3d4", "It\tstopped")) == Outcome(
        QUIET, reply_on=KeepReport("C3d4", "It\tstopped")
    )
    assert run(QUIET, SendReport("C3d4", "   ")) == Outcome(
        QUIET, reply_on=KeepReport("C3d4", "   ")
    )
    assert run(QUIET, SendReport("C3d4")) == Outcome(
        QUIET, reply_on=KeepReport("C3d4", "")
    )
    assert run(QUIET, SendReport("C3d4", " " * (int(LONGEST) + 1))) == Outcome(
        QUIET, rejected=Rejected("send_report.too_long")
    )
