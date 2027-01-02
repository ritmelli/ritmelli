from collections.abc import Callable

from ritmelli.kernel import Emit, runs
from ritmelli.ports.reports.effects import (
    FreezeReport,
    KeepReport,
    ReadReports,
    ReportRefused,
    ReportsRead,
    TakeBackCode,
)

taking_back: list[Callable[[], None]] = []


@runs(FreezeReport, rail="general")
def freeze_report(effect: FreezeReport, emit: Emit, /) -> None:
    emit(ReportRefused(effect, "closed"))


@runs(KeepReport, rail="general")
def keep_report(effect: KeepReport, emit: Emit, /) -> None:
    emit(ReportRefused(effect, "closed"))


@runs(TakeBackCode, rail="storage")
def take_back_code(_effect: TakeBackCode, _emit: Emit, /) -> None:
    """With no sender in this run there is no code, and nothing happens."""
    for take_back in taking_back:
        take_back()


@runs(ReadReports, rail="general")
def read_reports(effect: ReadReports, emit: Emit, /) -> None:
    emit(ReportsRead(effect, ()))
