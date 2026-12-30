import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from unittest.mock import DEFAULT, Mock

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics import calls
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.calls_test import Told
from ritmelli.diagnostics.journal import PULSE_S
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath import crashes, start
from ritmelli.machine.aftermath.readers import Opening, readers
from ritmelli.machine.aftermath.updater_silent_test import DAY
from ritmelli.machine.protected_folder_refusal_test import ME
from ritmelli.machine.protected_folder_test import APP, SY
from ritmelli.machine.windows_log import Logged
from ritmelli.machine.windows_log_test import AT, Wevtapi, read, xml
from ritmelli.reports.allowlist_test import SECRETS
from ritmelli.storage import disk

T = 1_798_000_000.0
NOW = T + PULSE_S + 30
BEGAN = datetime.fromtimestamp(T, UTC)


class PC:
    """Its clock at NOW, its event log, the oldest event first, each with one more text
    after the path than the one before, and what the reader told."""

    def __init__(self, recorded: Told, patch: pytest.MonkeyPatch, logs: Path) -> None:
        self.log, self.recorded, self.bookmark = list[Logged](), recorded, "null"
        self.windows: Wevtapi | None = None
        self.patch, self.logs = patch, logs
        patch.setattr(crashes.time, "time", lambda: NOW)
        patch.setattr(crashes.windows_log, "events", self.events)

    def events(self, source: str, number: int, stopped: Event) -> Iterator[Logged]:
        assert (source, number, stopped.is_set()) == ("Application Error", 1000, False)
        yield from read(self.windows, stopped) if self.windows else reversed(self.log)

    def crash(
        self,
        pid: str,
        at: float,
        name: str,
        others: str = "",
        *,
        folder: str = APP,
        account: str | None = ME,
        opened: str = "0",
    ) -> None:
        about = (others, pid, opened, rf"{folder}\{name}")
        about += (others,) * len(self.log)
        texts = (name, *[others] * 5, "c0000005", *about)
        self.log.append(Logged(len(self.log) + 1, at, account, texts))

    def ran_before(self, start: Record, last_alive: float = T) -> None:
        before = diagnostics.Previous(start, last_alive, None, (), ())
        self.patch.setattr(diagnostics, "previous", lambda: before)

    def turn(self) -> list[tuple[str, int, bool]]:
        """The app opens and the reader has one turn. Gives the crashes it told."""
        self.recorded.clear()
        opening = Opening(Path(APP), self.logs, Event())
        kept = readers["crashes"](opening, json.loads(self.bookmark))
        self.bookmark = json.dumps(kept)
        return [(r["process"], r["numbers"]["pid"], r["opens"]) for r in self.recorded]


@pytest.fixture
def pc(recorded: Told, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> PC:
    return PC(recorded, monkeypatch, tmp_path)


def test_each_crash_is_told_once_even_after_a_clock_or_log_reset(pc: PC) -> None:
    assert pc.turn() == []
    pc.crash("0x2134", T, "ritmelli.exe")
    pc.crash("2d84", T, "AUDIODG.EXE")
    assert pc.turn() == [("app", 0x2134, True), ("filter", 0x2D84, False)]
    assert [each["numbers"]["exception"] for each in pc.recorded] == [0xC0000005] * 2
    for at in (T, T + 9, T - 9):
        pc.crash("0x4", at, "audiodg.exe")
        assert [pc.turn(), pc.turn()] == [[("filter", 4, False)], []]
    pc.log.clear()
    assert pc.turn() == []
    pc.crash("0x5", T + 9, "ritmelli.exe")
    assert [pc.turn(), pc.turn()] == [[("app", 5, True)], []]
    pc.log.clear()
    pc.patch.setattr(crashes, "MOST", 3)
    for _ in range(3):
        pc.crash("0x6", T - 60, "ritmelli.exe")
    assert [pc.turn(), pc.turn()] == [[("app", 6, True)] * 3, []]


def event(record: int, name: str = "ritmelli.exe") -> str:
    data = f"<Data>{name}</Data>" + "<Data/>" * 5 + "<Data>c0000005</Data><Data/>"
    path = rf"<Data>0</Data><Data>{APP}\{name}</Data>"
    return xml(record, f"{data}<Data>{record:x}</Data>{path}")


def retry_first_read(pc: PC, file: Path, *, reopen: bool) -> None:
    opening = Opening(Path(APP), pc.logs, Event())
    reading = start.Reading(file, opening)
    pc.recorded.clear()
    pc.windows = log = Wevtapi(None)
    new = event(11, "audiodg.exe")
    now = AT + 30 if reopen else AT - 10
    pc.patch.setattr(crashes.time, "time", lambda: now)
    if reopen:
        pc.ran_before({}, AT)
        log.told[2] = new
    refused_once = Mock(wraps=disk.write_bytes, side_effect=[OSError, DEFAULT])
    with pc.patch.context() as full:
        full.setattr(disk, "write_bytes", refused_once)
        reading.turn()
    wheres = [r["where"] for r in pc.recorded]
    assert wheres == ["aftermath.bookmarks", "aftermath.crashes"]
    now = AT + 600
    if reopen:
        pc.ran_before({}, now)
        reading = start.Reading(file, opening)
    old_time = "04:40:00" if reopen else "05:39:49"
    log.told.update({1: event(10).replace("05:40:00", old_time), 2: new})
    reading.turn()
    reading.turn()
    _, _, crash = pc.recorded
    assert (crash["process"], crash["numbers"]["pid"]) == ("filter", 11)


def test_retry_after_a_render_error(pc: PC, tmp_path: Path) -> None:
    assert pc.turn() == []
    pc.windows = log = Wevtapi(None)
    with pytest.raises(OSError, match=r"^5$"):
        pc.turn()
    log.told[1] = event(10)
    assert pc.turn() == [("app", 10, True)]
    log.told.update({2: None, 3: event(12)})
    with pytest.raises(OSError, match=r"^5$"):
        pc.turn()
    assert pc.recorded == []
    log.told[2] = event(11)
    assert [pc.turn(), pc.turn()] == [[("app", 11, True), ("app", 12, True)], []]

    for bookmark in ("null", "[11, 0, -1]"):
        pc.bookmark = bookmark
        pc.windows = log = Wevtapi(None, event(11))
        assert pc.turn() == []
        assert log.left == [1]
        log.told[1] = event(10)
        log.told[3] = event(12, "audiodg.exe")
        assert [pc.turn(), pc.turn()] == [[("filter", 12, False)], []]

    pc.patch.setattr(start, "readers", {"crashes": readers["crashes"]})
    pc.patch.setattr(calls, "AGAIN_S", 0.0)
    retry_first_read(pc, tmp_path / "fresh", reopen=False)
    retry_first_read(pc, tmp_path / "prior", reopen=True)


def test_with_no_good_bookmark_only_crashes_since_the_run_before_are_told(
    pc: PC,
) -> None:
    def first_turn(line: Record, *last_alive: float) -> list[int]:
        pc.bookmark = "null"
        pc.ran_before(line, *last_alive)
        return [pid for _, pid, _ in pc.turn()]

    for pid, at in enumerate((T - PULSE_S - 1, T - 0.5, T, NOW, NOW + 0.5)):
        pc.crash(f"{pid}", at, "audiodg.exe")
    line: Record = {"at": BEGAN.isoformat(), "pid": 0}
    assert [first_turn(line), pc.turn()] == [[2, 3], []]
    no_zone = (BEGAN - timedelta(days=1)).replace(tzinfo=None).isoformat()
    for damaged in ({}, {"at": 5}, {"at": "x"}, {"at": no_zone}):
        assert first_turn(damaged) == [1, 2, 3], damaged
    for last_alive in (T - DAY, T + DAY):
        pc.log.clear()
        died = (last_alive - PULSE_S + 1, last_alive + PULSE_S - 1)
        for pid, at in enumerate((T - 2 * DAY, *died, T + 2 * DAY)):
            pc.crash(f"{pid}", at, "ritmelli.exe")
        assert first_turn(line, last_alive) == [1, 2], last_alive

    pc.log.clear()
    line = {"at": (BEGAN - timedelta(hours=1)).isoformat()}
    pc.crash("0x1", T - 3601, "ritmelli.exe")
    pc.crash("0x2", T - 3600, "ritmelli.exe")
    pc.crash("0x3", T - 1800, "ffmpeg.exe")
    assert [first_turn(line), pc.turn()] == [[2, 3], []]
    since = [("app", 2, True), ("ffmpeg", 3, False)]
    record, at, total = json.loads(pc.bookmark)
    numbers: list[Json] = [[0, at, total], [record, -5.0, total]]
    for damaged in (*numbers, [str(record), at, total], [record, str(at), total], 7):
        pc.bookmark = json.dumps(damaged)
        assert [pc.turn(), pc.turn()] == [since, []], damaged


def test_batches_resume_even_if_the_log_drops_the_last_event_read(pc: PC) -> None:
    pc.ran_before({"at": BEGAN.isoformat()})
    ffmpeg = [("ffmpeg", pid, False) for pid in range(200)]
    for _, pid, _ in ffmpeg:
        pc.crash(hex(pid), T, "ffmpeg.exe")
    pc.crash("0xabc", T + DAY, "ritmelli.exe")
    pc.crash("0xdef", T, "deno.exe")
    assert pc.turn() == ffmpeg
    pc.windows = Wevtapi(None)
    with pytest.raises(OSError):
        pc.turn()
    pc.windows = None
    pc.crash("1", T - DAY, "audiodg.exe")
    pc.ran_before({}, T + DAY)
    with pc.patch.context() as later:
        later.setattr(crashes.time, "time", lambda: T + DAY + 1)
        assert pc.turn() == [("deno", 0xDEF, False), ("filter", 1, False)]
        assert pc.turn() == []
    pc.log.pop()
    pc.bookmark = "null"
    pc.ran_before({"at": BEGAN.isoformat()})
    pc.patch.setattr(crashes, "MOST", 201)
    assert [pc.turn(), pc.turn()] == [[*ffmpeg, ("deno", 0xDEF, False)], []]

    pc.log.clear()
    pc.bookmark = "null"
    pc.patch.setattr(crashes, "MOST", 2)
    for pid in range(8):
        pc.crash(f"{pid}", T if pid > 2 else T - 1, "ritmelli.exe")
        pc.crash("0", T, "notepad.exe")
    turns = [pc.turn()]
    del pc.log[:10]
    turns += [pc.turn() for _ in range(3)]
    pids = [[pid for _, pid, _ in turn] for turn in turns]
    assert pids == [[3, 4], [5, 6], [7], []]


def test_a_crash_says_which_program_it_was_and_a_task_apart(pc: PC) -> None:
    pc.turn()
    for account in (ME, None, SY):
        pc.crash("1", T, "ritmelli.exe", folder="D:", account=account)
    pc.crash("2", T, "audiodg.exe", folder="D:", account=SY)
    for name in ("ffmpeg.exe", "deno.exe", "notepad.exe"):
        pc.crash("3", T, name, APP, folder=rf"{APP}\_internal\bin".upper())
        pc.crash("4", T, name, APP, folder=f"{APP}2")
    pc.crash("5", NOW, "ritmelli.exe", account=SY)
    named = [("app", 1, True)] * 2 + [("system", 1, True), ("filter", 2, False)]
    named += [("ffmpeg", 3, False), ("deno", 3, False), ("system", 5, True)]
    assert pc.turn() == named


def test_no_event_text_gets_out(pc: PC, capsys: pytest.CaptureFixture[str]) -> None:
    pc.turn()
    for secret in SECRETS:
        for pid, name in (("1", "audiodg.exe"), ("2", "ritmelli.exe"), ("3", secret)):
            pc.crash(pid, T, name, secret, folder=secret, account=secret)
        for texts in (("ritmelli.exe", *[secret] * 14), ("x",)):
            pc.log.append(Logged(len(pc.log) + 1, T, secret, texts))
    assert pc.turn() == [("filter", 1, False), ("app", 2, True)] * len(SECRETS)
    everything = f"{pc.recorded}{pc.bookmark}{capsys.readouterr()}"
    assert not [secret for secret in SECRETS if secret in everything]
