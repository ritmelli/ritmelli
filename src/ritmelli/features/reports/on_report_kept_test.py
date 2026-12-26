from ritmelli.features.reports.on_report_kept import report_kept
from ritmelli.kernel import Outcome, State
from ritmelli.ports.reports.effects import KeepReport, ReportKept


def test_a_report_on_disk_is_an_ok_with_no_data() -> None:
    kept = ReportKept(KeepReport("a1b2", "the music stopped"))
    assert report_kept(State(), kept) == Outcome(State())
