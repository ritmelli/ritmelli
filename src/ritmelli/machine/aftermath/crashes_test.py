import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.calls_test import Told
from ritmelli.diagnostics.journal import PULSE_S
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath import crashes
from ritmelli.machine.aftermath.readers import Opening, readers
from ritmelli.machine.protected_folder_refusal_test import ME
from ritmelli.machine.protected_folder_test import APP, SY
from ritmelli.machine.windows_log import Logged
from ritmelli.reports.allowlist_test import SECRETS

T = 1_798_000_000.0
NOW = T + PULSE_S + 30
BEGAN = datetime.fromtimestamp(T, UTC)
DAY = 86_400.0
TICKS_FROM = datetime(1601, 1, 1, tzinfo=UTC)


class PC:
    """Its clock, at NOW first, its event log, the oldest event first, each with one
    more text after the path than the one before, the folder of its journal, and what
    the reader told."""

    def __init__(self, logs: Path, recorded: Told, patch: pytest.MonkeyPatch) -> None:
        self.log, self.recorded, self.bookmark = list[Logged](), recorded, "null"
        self.logs, self.patch, self.now = logs, patch, NOW
        patch.setattr(crashes.time, "time", lambda: self.now)
        patch.setattr(crashes.windows_log, "events", self.events)

    def events(self, source: str, number: int, stopped: Event) -> Iterator[Logged]:
        assert (source, number, stopped.is_set()) == ("Application Error", 1000, False)
        yield from reversed(self.log)

    def crash(
        self,
        pid: str,
        at: float,
        name: str,
        others: str = "",
        *,
        folder: str = APP,
        account: str | None = ME,
        began: float = T - DAY,
    ) -> None:
        lived = datetime.fromtimestamp(began, UTC) - TICKS_FROM
        ticks = f"0x{lived // timedelta(microseconds=1) * 10:x}"
        about = (others, pid, ticks, rf"{folder}\{name}", *[others] * len(self.log))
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
def pc(tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch) -> PC:
    return PC(tmp_path, recorded, monkeypatch)


def test_each_crash_from_now_on_is_told_once_also_past_a_clock_put_back_or_a_new_log(
    pc: PC,
) -> None:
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
    for _ in range(3):
        pc.crash("0x6", T - 60, "ritmelli.exe")
    assert [pc.turn(), pc.turn()] == [[("app", 6, True)] * 3, []]


def test_with_no_bookmark_a_crash_is_new_from_the_start_of_the_run_before(
    pc: PC,
) -> None:
    def first_turn(start: Record, *last_alive: float) -> list[int]:
        pc.bookmark = "null"
        pc.ran_before(start, *last_alive)
        return [pid for _, pid, _ in pc.turn()]

    for pid, at in enumerate((T - PULSE_S - 1, T - 0.5, T, NOW, NOW + 0.5)):
        pc.crash(f"{pid}", at, "audiodg.exe")
    assert pc.turn() == []
    start: Record = {"at": BEGAN.isoformat(), "pid": 0}
    assert [first_turn(start), pc.turn()] == [[2, 3], []]
    no_zone = (BEGAN - timedelta(days=1)).replace(tzinfo=None).isoformat()
    for damaged in ({}, {"at": 5}, {"at": "x"}, {"at": no_zone}):
        assert first_turn(damaged) == [1, 2, 3], damaged
    for last_alive in (T - DAY, T + DAY):
        pc.log.clear()
        died = (last_alive - PULSE_S + 1, last_alive + PULSE_S - 1)
        for pid, at in enumerate((T - 2 * DAY, *died, T + 2 * DAY)):
            pc.crash(f"{pid}", at, "ritmelli.exe")
        assert first_turn(start, last_alive) == [1, 2], last_alive


def test_a_damaged_bookmark_tells_again_only_what_came_since_the_run_before(
    pc: PC,
) -> None:
    pc.ran_before({"at": BEGAN.isoformat()})
    pc.crash("0x1", T - 1, "ritmelli.exe")
    pc.crash("0x2", T, "ritmelli.exe")
    since = [("app", 2, True)]
    assert pc.turn() == since
    record, at, total = json.loads(pc.bookmark)
    numbers: list[Json] = [[0, at, total], [record, -5.0, total]]
    for damaged in (*numbers, [str(record), at, total], [record, str(at), total], 7):
        pc.bookmark = json.dumps(damaged)
        assert [pc.turn(), pc.turn()] == [since, []], damaged


def test_a_read_tells_up_to_its_limit_and_the_next_goes_on_also_in_a_log_with_no_last(
    pc: PC,
) -> None:
    pc.patch.setattr(crashes, "MOST", 2)
    pc.ran_before({"at": BEGAN.isoformat()})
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
    named = [("app", 1, True)] * 2 + [("system", 1, True), ("filter", 2, False)]
    assert pc.turn() == [*named, ("ffmpeg", 3, False), ("deno", 3, False)]


def test_no_text_of_an_event_gets_out(
    pc: PC, capsys: pytest.CaptureFixture[str]
) -> None:
    pc.turn()
    for secret in SECRETS:
        for pid, name in (("1", "audiodg.exe"), ("2", "ritmelli.exe"), ("3", secret)):
            pc.crash(pid, T, name, secret, folder=secret, account=secret)
        for texts in (("ritmelli.exe", *[secret] * 14), ("x",)):
            pc.log.append(Logged(len(pc.log) + 1, T, secret, texts))
    assert pc.turn() == [("filter", 1, False), ("app", 2, True)] * len(SECRETS)
    everything = f"{pc.recorded}{pc.bookmark}{capsys.readouterr()}"
    assert not [secret for secret in SECRETS if secret in everything]
