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
    assert run(State(), SendReport("a1b2", "é" * (int(LONGEST) + 1))) == Outcome(
        State(), rejected=Rejected("send_report.too_long")
    )
