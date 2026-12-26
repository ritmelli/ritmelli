import json
import re
from collections.abc import Callable
from datetime import datetime, timedelta, tzinfo
from pathlib import Path
from typing import NoReturn, Self, override

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine import filter_dll, mic_setup, tasks
from ritmelli.machine.aftermath import mic_setup as reader
from ritmelli.machine.aftermath.start_test import opened
from ritmelli.machine.mic_setup_result_test import MISSING, TEXT, no_dll
from ritmelli.machine.mic_setup_result_test import kept as kept
from ritmelli.machine.mic_setup_test import pc as pc
from ritmelli.reports.allowlist_test import SECRETS


@pytest.fixture
def result(kept: Callable[[], Record], tmp_path: Path) -> Path:
    """The file that a mic setup with nothing wrong left."""
    assert mic_setup.main(["instala-todos"]) == 0
    return tmp_path / "microfone" / "result.json"


def told(app: Path, recorded: Told, state: bytes | None = None) -> list[object]:
    """The app opens twice and reads what is there twice each time, with that state of
    the update task. Gives the process and the place of each fault, and the code and the
    numbers of each reason. No secret is in them or in the bookmarks."""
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
    by_the_setup = ["--saida", str(tmp_path / "microfone.json")]
    for arguments, by_task in ((by_the_setup, False), ([], True)):
        assert mic_setup.main(["instala-todos", *arguments]) == 1
        failed = ("mic_setup.failed", {"by_task": by_task, "microphones": 0})
        assert told(tmp_path, recorded) == [("mic_setup", "mic_setup"), failed]
        fault = recorded[0]
        assert (fault["opens"], fault["fault"]["type"]) == (True, MISSING)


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


def test_a_mic_setup_with_no_end_is_told_once_its_time_is_over(
    result: Path, tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same file is read again later, or by a clock set back since."""
    [minutes] = re.findall("<ExecutionTimeLimit>PT(.+)M<", tasks.MIC_XML)
    longest, age = timedelta(minutes=int(minutes)), timedelta()

    class Clock(datetime):
        @classmethod
        @override
        def now(cls, tz: tzinfo | None = None) -> Self:
            return cls.fromisoformat(json.loads(result.read_bytes())["at"]) + age

    def killed(*_: object) -> NoReturn:
        raise SystemExit

    monkeypatch.setattr(reader, "datetime", Clock)
    monkeypatch.setattr(filter_dll, "place", killed)
    soon = longest - timedelta(milliseconds=1)
    unended = ("mic_setup.did_not_end", {"by_task": True})
    for late in (longest, -longest):
        with pytest.raises(SystemExit):
            mic_setup.main(["instala-todos"])
        for each, want in ((soon, []), (-soon, []), (late, [unended])):
            age = each
            assert told(tmp_path, recorded) == want


def test_a_damaged_result_tells_one_error_of_the_read_and_what_is_still_whole(
    result: Path, tmp_path: Path, recorded: Told
) -> None:
    broken, whole = ("app", "aftermath.mic_setup"), json.loads(result.read_bytes())
    unended = {"ended": False, "by_task": True}
    damaged = [unended | {"at": at} for at in (TEXT, "2026-12-26T13:31:00", 5)]
    names = ("by_task", "ok", "faults", "failed_microphones")
    damaged += [whole | {name: TEXT} for name in names]
    texts = [json.dumps(left) for left in (*damaged, unended, [TEXT])]
    for each in (*texts, texts[-1][:-9]):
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
