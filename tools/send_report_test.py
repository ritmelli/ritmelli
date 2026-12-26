import json
import runpy
import sys
import time
from pathlib import Path

import pytest
import send_report

from ritmelli.reports.destination import DSN
from ritmelli.reports.post_test import Answering
from ritmelli.reports.post_test import dsn as dsn
from ritmelli.reports.report import Report
from ritmelli.reports.report_test import NOW, REPORT


@pytest.fixture(autouse=True)
def no_real_project(dsn: str, monkeypatch: pytest.MonkeyPatch) -> None:
    for channel in DSN:
        monkeypatch.setitem(DSN, channel, dsn + channel)


@pytest.fixture
def written(tmp_path: Path) -> str:
    file = tmp_path / "report.json"
    file.write_text(json.dumps(REPORT), "utf-8")
    return str(file)


def ran(monkeypatch: pytest.MonkeyPatch, *argv: str) -> object:
    monkeypatch.setattr(sys, "argv", [send_report.__file__, *argv])
    with pytest.raises(SystemExit) as done:
        runpy.run_path(send_report.__file__, run_name="__main__")
    return done.value.code


def test_a_report_file_reaches_the_test_project_whole_and_its_id_is_printed(
    written: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    Answering.reply = b"HTTP/1.1 200 OK\r\n\r\n"
    monkeypatch.setattr(time, "time", lambda: NOW)
    assert ran(monkeypatch, written, "--to", "test") == 0
    assert capsys.readouterr().out == "200 1f\n"
    report = Report.read(REPORT)
    assert report
    [(path, _, _, body)] = Answering.received
    assert (path, body) == ("/api/4512test/envelope/", report.envelope(NOW))


def test_a_report_that_sentry_does_not_take_exits_with_1(
    written: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    replies = {
        b"HTTP/1.1 429 Too Many Requests\r\n\r\n": "429 1f\n",
        b"HTTP/1.1 2": "no answer 1f\n",
    }
    for reply, said in replies.items():
        Answering.reply = reply
        assert ran(monkeypatch, written, "--to", "test") == 1
        assert capsys.readouterr().out == said


def test_any_other_project_or_a_file_with_no_report_sends_nothing(
    written: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    gone = tmp_path / "gone.json"
    blank = tmp_path / "blank.json"
    blank.write_text("null", "utf-8")
    other = tmp_path / "limits.json"
    other.write_text("{}", "utf-8")
    several = tmp_path / "reports.json"
    several.write_text("[]", "utf-8")
    refused = {
        (written, "--to", "production"): "--to",
        (written,): "--to",
        (str(gone), "--to", "test"): f"{gone}: there is no such file",
        (str(blank), "--to", "test"): f"{blank}: its JSON is null",
        (str(other), "--to", "test"): f"{other}: it holds no report",
        (str(several), "--to", "test"): f"{several}: it holds no report",
    }
    for argv, why in refused.items():
        assert ran(monkeypatch, *argv) == 2, argv
        assert why in capsys.readouterr().err.splitlines()[-1]
    assert Answering.received == []
