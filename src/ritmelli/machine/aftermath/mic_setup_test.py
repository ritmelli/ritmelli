import json
import os
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine import filter_dll, mic_setup, tasks
from ritmelli.machine.aftermath import mic_setup as reader
from ritmelli.machine.aftermath.start_test import opened
from ritmelli.machine.aftermath.updater import MOST_BYTES
from ritmelli.machine.mic_setup_result_test import MISSING, TEXT, no_dll
from ritmelli.machine.mic_setup_result_test import kept as kept
from ritmelli.machine.mic_setup_test import pc as pc
from ritmelli.reports.allowlist_test import SECRETS


@pytest.fixture
def result(kept: Callable[[], Record], tmp_path: Path) -> Path:
    assert mic_setup.main(["instala-todos"]) == 0
    return tmp_path / "microfone" / "result.json"


def before_growth(file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stat, small = Path.stat, file.stat()

    def earlier(path: Path, **options: Any) -> os.stat_result:
        return small if path == file else stat(path, **options)

    monkeypatch.setattr(Path, "stat", earlier)


def told(app: Path, recorded: Told, state: bytes | None = None) -> list[object]:
    """Check for secrets in records and bookmarks over two reads per opening."""
    recorded.clear()
    for _ in range(2):
        opened(app, state, state)
    bookmarks = (app / "data/logs/aftermath.json").read_text("utf-8")
    assert not [secret for secret in SECRETS if secret in f"{recorded}{bookmarks}"]
    return [
        (r["process"], r["where"]) if "where" in r else (r["code"], r["numbers"])
        for r in recorded
    ]


def test_a_mic_setup_that_failed_tells_its_error_and_who_started_it_once(
    result: Path, tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(filter_dll, "place", no_dll)
    for by_the_setup in (["--saida", str(tmp_path / "microfone.json")], []):
        assert mic_setup.main(["instala-todos", *by_the_setup]) == 1
        failed = ("mic_setup.failed", {"by_task": not by_the_setup, "microphones": 0})
        assert told(tmp_path, recorded) == [("mic_setup", "mic_setup"), failed]
        assert (recorded[0]["opens"], recorded[0]["fault"]["type"]) == (True, MISSING)


def test_each_error_of_the_check_is_told_also_when_the_mic_setup_went_well(
    result: Path, tmp_path: Path, recorded: Told
) -> None:
    assert told(tmp_path, recorded) == []
    did_not_open = diagnostics.described(OSError(TEXT), "mic_check") | {"opens": False}
    faults = [did_not_open, diagnostics.described(TimeoutError(TEXT), "mic_check")]
    left = json.loads(result.read_bytes()) | {"version": TEXT, "faults": faults}
    result.write_text(json.dumps(left), "ascii")
    assert told(tmp_path, recorded) == [("mic_check", "mic_check")] * 2
    assert [each["opens"] for each in recorded] == [False, True]


def test_the_final_swap_retries_after_a_read(kept: Callable[[], Record]) -> None:
    swaps = [mock.DEFAULT, PermissionError(13, TEXT), mock.DEFAULT]
    with mock.patch.object(os, "replace", wraps=os.replace, side_effect=swaps):
        assert mic_setup.main(["instala-todos"]) == 0
    assert kept()["ended"] is True


def test_a_mic_setup_with_no_end_is_told_once_its_time_is_over(
    result: Path, tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same file is read again later, or by a clock set back since."""
    [minutes] = re.findall("<ExecutionTimeLimit>PT(.+)M<", tasks.MIC_XML)
    longest, clock = timedelta(minutes=int(minutes)), mock.Mock(wraps=datetime)
    monkeypatch.setattr(reader, "datetime", clock)
    monkeypatch.setattr(filter_dll, "place", mock.Mock(side_effect=SystemExit))
    soon = longest - timedelta(milliseconds=1)
    for late, by_the_setup in ((longest, []), (-timedelta(days=1), ["--saida", "x"])):
        with pytest.raises(SystemExit):
            mic_setup.main(["instala-todos", *by_the_setup])
        began = datetime.fromisoformat(json.loads(result.read_bytes())["at"])
        unended = ("mic_setup.did_not_end", {"by_task": not by_the_setup})
        for age, want in ((soon, []), (-soon, []), (late, [unended])):
            clock.now.return_value = began + age
            assert told(tmp_path, recorded) == want


def test_a_damaged_result_tells_one_error_of_the_read_and_what_is_still_whole(
    result: Path, tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One that grows once its size was taken still looks small by its path."""
    broken, whole = ("app", "aftermath.mic_setup"), json.loads(result.read_bytes())
    unended = {"ended": False, "at": "2026-12-26T13:31:00Z", "by_task": True}
    bad = [unended | {"at": "2026-12-26T13:31:00"}, unended | {"by_task": TEXT}]
    bad += [whole | {n: TEXT} for n in "by_task ok faults failed_microphones".split()]
    full = json.dumps(whole).rjust(MOST_BYTES)
    before_growth(result, monkeypatch)
    result.write_text(full, "ascii")
    assert told(tmp_path, recorded) == []
    for each in (*map(json.dumps, bad), f" {full}"):
        result.write_text(each, "ascii")
        assert (told(tmp_path, recorded), each) == ([broken], each)
    check = diagnostics.described(OSError(TEXT), "mic_check")
    setup = diagnostics.described(OSError(TEXT), "mic_setup")
    torn = check | {"where": TEXT}
    failed = ("mic_setup.failed", {"by_task": True, "microphones": 2})
    for faults, fault, still in (
        ([torn, check], setup, ("mic_check", "mic_setup")),
        ([check], torn, ("mic_check",)),
    ):
        left = {"ok": False, "failed_microphones": 2, "faults": faults, "fault": fault}
        result.write_text(json.dumps(whole | left), "ascii")
        want = [*((each, each) for each in still), failed, broken]
        assert told(tmp_path, recorded) == want
    result.unlink()
    result.mkdir()
    assert told(tmp_path, recorded) == [broken] * 2
