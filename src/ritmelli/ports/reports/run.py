from ritmelli.kernel import Emit, runs
from ritmelli.ports.reports.effects import (
    FreezeReport,
    KeepReport,
    ReadReports,
    ReportRefused,
    ReportsRead,
)


@runs(FreezeReport, rail="general")
def freeze_report(effect: FreezeReport, emit: Emit, /) -> None:
    emit(ReportRefused(effect, "closed"))


@runs(KeepReport, rail="general")
def keep_report(effect: KeepReport, emit: Emit, /) -> None:
    emit(ReportRefused(effect, "closed"))


@runs(ReadReports, rail="general")
def read_reports(effect: ReadReports, emit: Emit, /) -> None:
    emit(ReportsRead(effect, ()))
