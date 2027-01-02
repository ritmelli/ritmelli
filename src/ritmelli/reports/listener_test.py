import json
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import LiteralString
from unittest.mock import Mock

import pytest

from ritmelli import diagnostics
from ritmelli.audio.core.meters import Meter
from ritmelli.audio.mock import meter
from ritmelli.diagnostics.journal import journal
from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.ports.sound_device.start_test import until
from ritmelli.reports import allowlist, compose, listener, post, start
from ritmelli.reports.compose import Context, WrittenBy
from ritmelli.reports.compose_test import waiting
from ritmelli.reports.installation import Installation
from ritmelli.reports.installation_test import YES
from ritmelli.reports.outline import Outline
from ritmelli.reports.post_test import Answering
from ritmelli.reports.post_test import dsn as dsn
from ritmelli.reports.spool import PAUSE
from ritmelli.reports.start_test import BUILT, App, arrived, put
from ritmelli.reports.start_test import built as built

METER = meter(1, 2.0)
STEP = {"kind": "step", "opens": False, "name": "skip", "up": 1.0}


@pytest.fixture(autouse=True)
def rested(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    Answering.reply = b"HTTP/1.1 503 Service Unavailable\r\n\r\n"
    rests: list[float] = []
    for module in (compose, listener):
        monkeypatch.setattr(module, "sleep", rests.append)
    monkeypatch.setattr(listener, "recent", [STEP].__mul__)
    monkeypatch.setattr(listener, "meter", lambda: METER)
    return rests


@contextmanager
def app(root: Path, saved: TelemetryState = YES, shown: str = "3") -> Generator[App]:
    with journal(root / "logs", BUILT._asdict()):
        diagnostics.health("a.early", opens=True)
        made = App(root, saved, shown)
        try:
            wrong()
            yield made
        finally:
            made.close()


def wrong(*codes: LiteralString) -> None:
    """Comes back once the listener is done with each."""
    for code in codes:
        diagnostics.health(code, opens=True)
    before = diagnostics.counted().get("a.done")
    diagnostics.reason("a.done")
    assert until(lambda: diagnostics.counted().get("a.done") != before)


def gathered() -> Context:
    [(_, gather)] = start.attached
    return gather()


def opened(root: Path) -> list[str]:
    told = [each["opened"] for each in waiting(root)]
    return [each.get("code") or each["where"] for each in told]


def seen(root: Path) -> dict[str, int]:
    keys = json.loads((root / "limits.json").read_bytes())["keys"]
    return {key: count["seen"] for key, count in keys.items()}


def test_only_after_a_yes_an_error_opens_a_report_with_what_the_app_knows(
    tmp_path: Path, rested: list[float], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(start, "windows", lambda: "10.0.26300")
    with app(tmp_path, TelemetryState(), "4") as now:
        now.choose(False)
        wrong("a.refused")
        made = [each.name for each in tmp_path.iterdir()]
        assert (made, rested) == (["logs"], [])
        now.choose(True)
        assert until(lambda: now.code.id is not None)
        wrong("a.wrong")
        assert until(lambda: arrived() != [])
        outline = Outline.of(now.keeper.snapshot().state, METER)
        assert rested == [PAUSE, PAUSE]
        wrong("a.wrong")
    [report] = waiting(tmp_path)
    assert report == report | {
        "version": BUILT.version,
        "commit": BUILT.commit,
        "windows": "10.0.26300",
        "text": "4",
        "installation": now.code.id,
        "outline": outline.fields,
        "sound": outline.sound,
        "counted": {"a.done": {"times": 2, "numbers": {}}},
    }
    steps = [(each["name"], each["times"]) for each in report["steps"]]
    assert (opened(tmp_path), steps) == (["a.wrong"], [("skip", 300)])
    assert seen(tmp_path) == {"a.wrong": 2}


def test_what_a_person_asks_for_notes_the_last_errors_and_has_no_code_after_a_no(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def noted() -> list[str]:
        return [record["code"] for record, by in gathered().noted if by == now_runs]

    monkeypatch.setattr(start, "windows", lambda: None)
    monkeypatch.setattr(start, "Sender", Mock())
    now_runs = WrittenBy(BUILT.version, BUILT.commit, "")
    with app(tmp_path) as now:
        now.code.draw(lambda: True)
        wrong("a.a")
        assert gathered().installation == now.code.id
        now.choose(False)
        wrong("a.b", "a.c", "a.d")
        assert now.code.id and gathered().installation is None
        assert noted() == ["a.early", "a.a", "a.b", "a.c", "a.d"]
        wrong("a.e")
        assert noted() == ["a.a", "a.b", "a.c", "a.d", "a.e"]
        [(reports, gather)] = start.attached
        draft = reports.draft(gather())
        assert draft and reports.keep(draft, "") == "kept"
    with app(tmp_path, shown="4"):
        assert gathered().installation is None
    assert seen(tmp_path) == {"a.a": 1, draft["id"]: 1}
    with app(tmp_path / "no answer", TelemetryState(), "4"):
        assert (gathered().text, noted()) == ("4", ["a.early"])


def test_the_tables_are_made_before_the_start_and_the_sender_shares_its_spool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    declared, fields = (getattr(allowlist, n) for n in ("_declared", "_fields_of"))
    declared.cache_clear()
    fields.cache_clear()
    monkeypatch.setattr(start, "Spool", spool := Mock())
    monkeypatch.setattr(allowlist, "fnmatchcase", fits := Mock(return_value=False))
    start.ready(Mock(), Installation(tmp_path), "3", tmp_path)
    assert fields.cache_info().currsize == len(declared()[0])
    codes = {each.args[1] for each in fits.mock_calls}
    assert codes == {*" ".join(allowlist.NUMBERS).split()}
    assert spool.call_count == 1


def test_an_error_while_a_report_is_made_counts_and_the_next_one_still_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    Installation(tmp_path).draw(lambda: True)
    with app(tmp_path):
        with monkeypatch.context() as broken:
            broken.setattr(listener, "meter", Mock(side_effect=OSError))
            wrong("a.first")
        wrong("a.second")
        assert diagnostics.counted()["reports.failed"].times == 1
    assert opened(tmp_path) == ["a.early", "a.second"]


def test_with_no_certificates_the_reports_of_the_run_wait_for_the_next_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    Installation(tmp_path).draw(lambda: True)
    put(tmp_path, "older", "0" * 32)
    monkeypatch.setattr(post, "tls", Mock(side_effect=(OSError, None)))
    with app(tmp_path):
        assert until(lambda: "older" not in [each["id"] for each in waiting(tmp_path)])
    assert (opened(tmp_path), arrived()) == (["a.early", "ritmelli-reports"], [])
    Answering.reply = b"HTTP/1.1 200 OK\r\n\r\n"
    with app(tmp_path):
        assert until(lambda: len(arrived()) == 2)


def test_a_report_with_a_code_that_a_no_took_back_is_not_kept_and_gives_its_place_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def answered() -> Meter:
        monkeypatch.setattr(listener, "meter", lambda: METER)
        now.choose(False, True)
        assert until(lambda: now.code.id not in (None, code))
        return METER

    monkeypatch.setattr(listener, "meter", answered)
    with app(tmp_path, TelemetryState()) as now:
        now.choose(True)
        assert until(lambda: now.code.id is not None)
        code = now.code.id
        wrong("a.wrong", "a.wrong")
    [report] = waiting(tmp_path)
    assert (report["installation"], report["seen"]) == (now.code.id, 2)
    assert arrived() in ([], [report["id"]])
