import json
from itertools import count

from ritmelli.kernel import Emit, runs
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

AT = "2026-01-01T00:00:00+00:00"
EXAMPLE = """{
  "format": 1,
  "at": "2026-01-01T00:00Z",
  "by_person": true,
  "noted": [{"at": "2026-01-01T00:00Z", "kind": "stall", "code": "stall.window"}],
  "steps": [{"ago": 3.2, "name": "volume", "role": "pc", "result": "ok"}]
}"""

ids = count()
frozen: list[ReportFrozen] = []
kept: dict[str, ListedReport] = {}
taken_back: list[TakeBackCode] = []


@runs(FreezeReport, rail="general")
def freeze_report(effect: FreezeReport, emit: Emit, /) -> None:
    new_id = f"{next(ids):032x}"
    text = json.dumps({"id": new_id, **json.loads(EXAMPLE)})
    frozen[:] = [ReportFrozen(effect, new_id, text)]
    emit(frozen[-1])


@runs(KeepReport, rail="general")
def keep_report(effect: KeepReport, emit: Emit, /) -> None:
    if not frozen or effect.id != frozen[-1].id:
        emit(ReportRefused(effect, "gone"))
        return
    text = json.dumps({**json.loads(frozen[-1].text), "said": effect.said})
    kept[effect.id] = ListedReport(effect.id, AT, False, text)
    emit(ReportKept(effect))


@runs(TakeBackCode, rail="storage")
def take_back_code(effect: TakeBackCode, _emit: Emit, /) -> None:
    taken_back.append(effect)


@runs(ReadReports, rail="general")
def read_reports(effect: ReadReports, emit: Emit, /) -> None:
    emit(ReportsRead(effect, tuple(kept.values())))
