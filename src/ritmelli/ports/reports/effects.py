from dataclasses import dataclass
from typing import Literal

from ritmelli.kernel import Effect, Event

RefusedReason = Literal["limit", "gone", "closed", "unsaved"]


@dataclass(frozen=True)
class FreezeReport(Effect):
    """The app writes a report of itself as it is now and holds it in memory, in place
    of the one it held before. Nothing goes to disk."""


@dataclass(frozen=True)
class ReportFrozen(Event):
    """The app holds the report `id`. `text` is the JSON that would leave the PC."""

    of: FreezeReport
    id: str
    text: str


@dataclass(frozen=True)
class KeepReport(Effect):
    """The report `id` goes to disk, to leave the PC as its ReportFrozen showed it, plus
    `said`: what the person wrote, up to 1,000 characters, or empty. The one who sends
    this effect holds `said` to that length. It works with the error reports off too."""

    id: str
    said: str


@dataclass(frozen=True)
class ReportKept(Event):
    """The report is on disk, waiting to leave the PC."""

    of: KeepReport


@dataclass(frozen=True)
class ReportRefused(Event):
    """No report was frozen or kept. `limit`: the person sent all the reports of one
    day. `gone`: the app no longer holds that report, since the person opened another
    one or turned the error reports off. `closed`: this version sends no report.
    `unsaved`: too many reports wait to leave, a no took back the code of this one, or
    the disk refused it."""

    of: FreezeReport | KeepReport
    reason: RefusedReason


@dataclass(frozen=True)
class TakeBackCode(Effect):
    """The installation code of before a no leaves the disk, or else the reports that
    carry it, with no answer. Sent before the SaveSettings of that no, it ends before
    they start: one thread runs them all."""


@dataclass(frozen=True)
class ReadReports(Effect):
    pass


@dataclass(frozen=True)
class ListedReport:
    """`at` is the time in UTC at which the report left the PC when `sent` is True, or
    at which it went to disk when it still waits. The JSON in `text` holds only the
    hour."""

    id: str
    at: str
    sent: bool
    text: str


@dataclass(frozen=True)
class ReportsRead(Event):
    """The reports that wait to leave the PC and the last ones that left."""

    of: ReadReports
    reports: tuple[ListedReport, ...]
