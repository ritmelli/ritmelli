import os
import time
from datetime import datetime
from pathlib import Path
from typing import LiteralString
from unittest.mock import Mock, patch

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics import calls, journal
from ritmelli.diagnostics.calls import Record, tell
from ritmelli.diagnostics.journal_test import lines
from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.machine.aftermath.start import FIRST_S
from ritmelli.machine.build import Build
from ritmelli.ports.sound_device.start_test import until
from ritmelli.reports import limits, listener
from ritmelli.reports.compose_test import waiting
from ritmelli.reports.installation_test import YES
from ritmelli.reports.listener_test import app, gathered, opened, seen, wrong
from ritmelli.reports.listener_test import rested as rested
from ritmelli.reports.post_test import dsn as dsn
from ritmelli.reports.run_before import earliest, run_before
from ritmelli.reports.start_test import BUILT, App
from ritmelli.reports.start_test import built as built
from ritmelli.storage import disk

OLDER = Build("0.900.0", "b0", "test")
STEP = {"kind": "step", "opens": False}
LOOKED = FIRST_S + 40.001
LEFT: dict[LiteralString, str] = {
    "updater": "OSError",
    "mic_setup": "KeyError",
    "mic_check": "ValueError",
}


def ran(
    root: Path,
    build: Build | None,
    *codes: LiteralString,
    up: float = LOOKED,
    broke: str = "",
) -> None:
    """A run that broke before anything heard it, so long after it began and 10 s after
    its last step. Windows can give two records one hour, so here each code has its own,
    and all of them are past when it ends."""
    clock = Mock(time=Mock(return_value=time.time()))
    clock.monotonic.return_value = calls.BEGAN + up - 10
    told = build._asdict() if build else {}
    with patch.object(calls, "time", clock), journal.journal(root / "logs", told):
        for name in ("skip", *["previous"] * 300):
            tell(STEP | {"name": name})
        clock.monotonic.return_value += 10
        if broke:
            diagnostics.fault(OSError(), broke)
        for code in codes:
            clock.time.return_value += 0.002
            wrong(code)
    assert until(lambda: time.time() > clock.time.return_value)


def agreed(root: Path, when: str = "") -> None:
    """A yes from long ago, or from the very time the error of this code came."""
    told = lines(root / "logs" / journal.FILE) if when else []
    came = [each["at"] for each in told if each.get("code") == when]
    since = datetime.fromisoformat(came[0]).timestamp() if came else 1.5
    disk.write(root / "installation.json", {"id": "0" * 32, "since": since})


def late(pid: int, ran_by: str) -> None:
    """What a look finds, after a check of the devices that broke just now. Only the
    crash of the app is noted as of another run."""
    diagnostics.child("mic_check", opens=True, seconds=1.0, exit=3)
    wrong()
    for process, name in LEFT.items():
        fault: Record = {"type": name, "frames": [], "causes": [], "numbers": {}}
        left: Record = {"kind": "fault", "opens": True, "where": "check"}
        assert diagnostics.passed(process, left | {"fault": fault})
        wrong()
    for process in ("app", "source"):
        diagnostics.crash(process, opens=True, exception=5, pid=pid)
        wrong()
    noted = [by.version for _, by in gathered().noted]
    assert noted == [*[BUILT.version] * 3, ran_by, BUILT.version]
    assert "reports.failed" not in diagnostics.counted()


def test_what_broke_the_run_before_opens_one_report_once_and_as_that_run_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = (
        (OLDER, "b.last", None),
        (None, "b.first", None),
        (OLDER, "b.first", None),
        (OLDER, "b.first", "10.0.22631"),
    )
    for n, (build, yes, windows) in enumerate(runs):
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
        noted = [by.version for _, by in gathered().noted]
        assert noted == [build.version if build else ""] * 2
        assert opened(root) == ["a.early", *["b.last"] * (n > 1)]
        if n > 1:
            [_, report] = waiting(root)
            assert not any(report[each] for each in ("outline", "sound", "counted"))
            by = [report[each] for each in ("version", "commit", "windows")]
            assert by == [OLDER.version, OLDER.commit, windows or ""]
            [step] = report["steps"]
            assert step == step | {"name": "previous", "times": 300, "ago": 10.0}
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


def test_what_was_told_late_needs_a_yes_from_before_it_can_have_happened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(limits, "CAPS", ())
    monkeypatch.setattr(calls, "BEGAN", time.monotonic() - 1000)
    pid = os.getpid()
    runs = (
        (OLDER, pid, LOOKED, False, (*LEFT, "app")),
        (OLDER, pid + 1, LOOKED, False, (*LEFT, "source")),
        (OLDER, pid, LOOKED, True, ("app",)),
        (OLDER, pid, LOOKED - 0.001, False, ("app",)),
        (None, pid, LOOKED, False, ()),
    )
    for n, (build, crashed, up, yes_in_it, opens) in enumerate(runs):
        root = tmp_path / str(n)
        codes: list[LiteralString] = ["b.before_the_yes"] * yes_in_it
        ran(root, build, *codes, up=up)
        agreed(root, *codes)
        with app(root):
            late(crashed, OLDER.version if build and crashed == pid else "")
        told = [each for each in waiting(root) if "code" not in each["opened"]]
        assert [each["opened"]["process"] for each in told] == ["mic_check", *opens]
        for each in told:
            ended = each["opened"]["process"] == "app"
            assert each["version"] == (OLDER if ended else BUILT).version
            assert {step["ago"] for step in each["steps"]} == {10.0 if ended else 600}
            assert bool(each["counted"]) != ended


def test_a_run_that_may_not_have_read_what_was_left_does_not_say_how_old_it_is(
    tmp_path: Path,
) -> None:
    left = (*LEFT, "source")
    runs = (
        ("home", 3, ()),
        ("home", 4, left),
        ("aftermath.bookmarks", 0, left),
        ("aftermath.filter_log", 0, ()),
        ("aftermath.updater", 0, ("updater",)),
        ("aftermath.mic_setup", 0, ("mic_setup", "mic_check")),
        ("aftermath.crashes", 0, ("source",)),
    )
    for n, (where, others, unknown) in enumerate(runs):
        root = tmp_path / str(n)
        codes: list[LiteralString] = ["b.wrong"] * others
        ran(root, OLDER, *codes, broke=where)
        with journal.journal(root / "logs", {}):
            before = run_before()
        for process in left:
            kind = "fault" if process in LEFT else "crash"
            since = earliest({"kind": kind, "process": process}, before)
            assert (since == limits.DAY_ONE) == (process in unknown)


def test_a_yes_of_now_opens_nothing_of_what_was_told_late_then_or_at_the_next_opening(
    tmp_path: Path,
) -> None:
    for ran_by in ("", OLDER.version):
        root = tmp_path / (ran_by or "none")
        if ran_by:
            ran(root, OLDER)
            file = root / "logs" / journal.FILE
            file.write_bytes(file.read_bytes().partition(b"\n")[0] + b"\n")
        with app(root, TelemetryState()) as now:
            now.choose(True)
            assert until(lambda at=now.code: at.id is not None)
            late(os.getpid(), ran_by)
        with app(root):
            pass
        told = [each["opened"] for each in waiting(root)]
        told = [each.get("code") or each["process"] for each in told]
        assert told == ["mic_check", "a.early"]


def test_a_torn_hour_hides_no_other_record_and_a_slow_disk_ends_the_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran(tmp_path, OLDER, "b.torn", "b.whole", "b.late")
    file = tmp_path / "logs" / journal.FILE
    told = file.read_text("utf-8")
    before, torn, after = told.partition('"code": "b.torn"')
    start, at, rest = before.rpartition('"at": "')
    file.write_text("".join((start, at, "x", rest, torn, after)), "utf-8")
    agreed(tmp_path)
    clock = Mock(side_effect=[0.0, 0.5, 1.0, 1.1])
    monkeypatch.setattr(listener, "monotonic", clock)
    with app(tmp_path):
        assert diagnostics.counted()["reports.failed"].times == 1
    assert opened(tmp_path) == ["b.whole", "a.early"]
