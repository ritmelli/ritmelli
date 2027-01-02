import os
from datetime import datetime
from pathlib import Path
from time import sleep
from typing import LiteralString
from unittest.mock import Mock

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics import journal
from ritmelli.diagnostics.calls import tell
from ritmelli.diagnostics.journal_test import lines
from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.machine.build import Build
from ritmelli.ports.sound_device.start_test import until
from ritmelli.reports import listener
from ritmelli.reports.compose_test import waiting
from ritmelli.reports.installation_test import YES
from ritmelli.reports.listener_test import app, gathered, opened, seen, wrong
from ritmelli.reports.listener_test import rested as rested
from ritmelli.reports.post_test import dsn as dsn
from ritmelli.reports.start_test import BUILT, App
from ritmelli.reports.start_test import built as built
from ritmelli.storage import disk

OLDER = Build("0.900.0", "b0", "test")
STEP = {"kind": "step", "opens": False, "name": "previous", "up": 1.0}


def ran(root: Path, build: Build | None, *codes: LiteralString) -> None:
    """A run that broke before anything heard it, each code after the last one."""
    with journal.journal(root / "logs", build._asdict() if build else {}):
        for _ in range(301):
            tell(STEP)
        for code in codes:
            wrong(code)
            sleep(0.002)


def agreed(root: Path, when: str = "") -> None:
    """A yes from long ago, or from the very time the error of this code came."""
    told = lines(root / "logs" / journal.FILE) if when else []
    came = [each["at"] for each in told if each.get("code") == when]
    since = datetime.fromisoformat(came[0]).timestamp() if came else 1.5
    disk.write(root / "installation.json", {"id": "0" * 32, "since": since})


def late(pid: int) -> None:
    diagnostics.crash("app", None, opens=True, pid=pid)
    ended = {"kind": "child", "opens": True, "numbers": {"pid": pid}}
    for process in ("updater", "mic_setup", "source"):
        tell(ended | {"process": process})
    wrong()


def test_what_broke_the_run_before_opens_one_report_once_and_as_that_run_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cases = ((OLDER, "b.last", None), (None, "b.first", None))
    after = ((OLDER, "b.first", None), (OLDER, "b.first", "10.0.22631"))
    for n, (build, yes, windows) in enumerate((*cases, *after)):
        root = tmp_path / str(n)
        monkeypatch.setattr(journal, "windows", lambda said=windows: said)
        agreed(root)
        with app(root):
            pass
        ran(root, build, "b.first", "b.last")
        agreed(root, yes)
        with journal.journal(root / "logs", {}):
            wrong()
            App(root, YES).close()
            App(root, YES).close()
        assert opened(root) == ["a.early", *["b.last"] * (n > 1)]
        if n > 1:
            [_, report] = waiting(root)
            assert not any(report[each] for each in ("outline", "sound", "counted"))
            by = [report[each] for each in ("version", "commit", "windows")]
            assert by == [OLDER.version, OLDER.commit, windows or ""]
            steps = [(each["name"], each["times"]) for each in report["steps"]]
            assert steps == [("previous", 300)]
            assert seen(root)["b.last"] == 1


def test_what_a_person_asks_for_also_notes_the_last_errors_of_the_run_before(
    tmp_path: Path,
) -> None:
    ran(tmp_path, OLDER, "b.a", "b.b", "b.c", "b.d", "b.e")
    with app(tmp_path, TelemetryState("off", "3")):
        noted = [(each["code"], by.version) for each, by in gathered().noted]
    before = [(f"b.{n}", OLDER.version) for n in "bcde"]
    assert noted == [*before, ("a.early", BUILT.version)]
    assert [each.name for each in tmp_path.iterdir()] == ["logs"]


def test_a_crash_needs_a_yes_older_than_this_run_and_what_others_left_one_older_still(
    tmp_path: Path,
) -> None:
    pid, left = os.getpid(), ("updater", "mic_setup")
    runs = (
        (OLDER, pid, False, ("app", *left)),
        (OLDER, pid + 1, False, ("app", *left)),
        (OLDER, pid, True, ("app",)),
        (OLDER, pid + 1, True, ()),
        (None, pid, False, ()),
    )
    for n, (build, crashed, yes_in_it, opens) in enumerate(runs):
        root = tmp_path / str(n)
        codes: list[LiteralString] = ["b.before_the_yes"] * yes_in_it
        ran(root, build, *codes)
        agreed(root, *codes)
        with app(root):
            late(crashed)
            assert "reports.failed" not in diagnostics.counted()
            noted = [by.version for _, by in gathered().noted]
        crash = OLDER if build and crashed == pid else BUILT
        by = [crash if each == "app" else BUILT for each in (*opens, "source")]
        assert noted == [BUILT.version, crash.version, *[BUILT.version] * 3]
        told = [each for each in waiting(root) if "code" not in each["opened"]]
        assert [each["opened"]["process"] for each in told] == [*opens, "source"]
        assert [each["version"] for each in told] == [each.version for each in by]
        assert [not each["counted"] for each in told] == [each is OLDER for each in by]
    root = tmp_path / "asked now"
    ran(root, OLDER)
    with app(root, TelemetryState()) as now:
        now.choose(True)
        assert until(lambda: now.code.id is not None)
        late(pid)
        diagnostics.crash("app", None, opens=True, pid=pid)
        wrong()
    with app(root):
        pass
    told = [each["opened"] for each in waiting(root)]
    told = [each.get("code") or each["process"] for each in told]
    assert told == ["source", "a.early"]


def test_a_torn_hour_hides_no_other_record_and_a_slow_disk_ends_the_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran(tmp_path, OLDER, "b.torn", "b.whole", "b.late")
    file = tmp_path / "logs" / journal.FILE
    told = file.read_text("utf-8").replace('"at": "', '"at": "x', 1)
    before, torn, after = told.partition('"code": "b.torn"')
    start, at, rest = before.rpartition('"at": "')
    file.write_text("".join((start, at, "x", rest, torn, after)), "utf-8")
    agreed(tmp_path)
    clock = Mock(side_effect=[0.0, 0.5, 1.0, 1.1])
    monkeypatch.setattr(listener, "monotonic", clock)
    with app(tmp_path):
        assert diagnostics.counted()["reports.failed"].times == 1
    assert opened(tmp_path) == ["b.whole", "a.early"]
