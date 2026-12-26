from ritmelli.features.reports.send_report import SendReport
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.ports.reports.effects import KeepReport
from ritmelli.testing import run


def test_the_reply_waits_for_that_report_to_be_kept_with_the_text_as_written() -> None:
    said = f" {'é' * 998}\n"
    assert run(State(), SendReport("a1b2", said)) == Outcome(
        State(), reply_on=KeepReport("a1b2", said)
    )


def test_a_report_with_nothing_written_is_kept_with_an_empty_text() -> None:
    assert run(State(), SendReport("a1b2")).reply_on == KeepReport("a1b2", "")


def test_a_text_of_1001_characters_is_refused_with_no_copy_of_it() -> None:
    assert run(State(), SendReport("a1b2", "é" * 1001)) == Outcome(
        State(), rejected=Rejected("send_report.too_long")
    )
