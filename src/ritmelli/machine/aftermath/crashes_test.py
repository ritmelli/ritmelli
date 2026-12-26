import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.calls_test import Told
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath import crashes
from ritmelli.machine.aftermath.readers import Opening, readers
from ritmelli.machine.windows_log import Logged
from ritmelli.reports.allowlist_test import SECRETS

T = 1_798_000_000.0
BEGAN = datetime.fromtimestamp(T, UTC)
APP = r"C:\Program Files\Ritmelli"
SYSTEM = "S-1-5-18"
PERSON = "S-1-5-21-1004336348-1177238915-682003330-1001"


class PC:
    """Its clock, 90 s past T, its event log, the oldest event first, each with one more
    text after the path than the one before, and what the reader told."""

    def __init__(self, recorded: Told, patch: pytest.MonkeyPatch) -> None:
        self.log, self.recorded, self.bookmark = list[Logged](), recorded, "null"
        self.patch = patch
        patch.setattr(crashes.time, "time", lambda: T + 90)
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
        account: str | None = PERSON,
    ) -> None:
        about = (others, pid, others, rf"{folder}\{name}", *[others] * len(self.log))
        texts = (name, *[others] * 5, "c0000005", *about)
        self.log.append(Logged(len(self.log) + 1, at, account, texts))

    def ran_before(self, start: Record) -> None:
        before = diagnostics.Previous(start, T, None, (), ())
        self.patch.setattr(diagnostics, "previous", lambda: before)

    def turn(self) -> list[tuple[str, int, bool]]:
        """The app opens and the reader has one turn. Gives the crashes it told."""
        self.recorded.clear()
        opening = Opening(Path(APP), Event())
        kept = readers["crashes"](opening, json.loads(self.bookmark))
        self.bookmark = json.dumps(kept)
        return [(r["process"], r["numbers"]["pid"], r["opens"]) for r in self.recorded]


@pytest.fixture
def pc(recorded: Told, monkeypatch: pytest.MonkeyPatch) -> PC:
    return PC(recorded, monkeypatch)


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
    for pid, at in (("1", T - 0.5), ("2", T), ("3", T + 90), ("4", T + 90.5)):
        pc.crash(pid, at, "audiodg.exe")
    for at in (T - 60, T + 150):
        pc.crash("5", at, "ritmelli.exe")
    pc.crash("5", T - 60, "audiodg.exe")
    assert pc.turn() == []
    itself = [("app", 5, True)] * 2
    since = [("filter", 2, False), ("filter", 3, False), *itself]
    pc.bookmark = "null"
    pc.ran_before({"at": BEGAN.isoformat(), "pid": 5})
    assert [pc.turn(), pc.turn()] == [since, []]
    no_zone = (BEGAN - timedelta(days=1)).replace(tzinfo=None).isoformat()
    for start in ({}, {"at": 5}, {"at": "x"}, {"at": no_zone}):
        pc.bookmark = "null"
        pc.ran_before({**start, "pid": 5})
        assert pc.turn() == itself, start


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


def test_a_read_tells_200_at_most_and_the_next_goes_on_also_once_the_log_drops_the_last(
    pc: PC,
) -> None:
    pc.turn()
    for pid in range(450):
        pc.crash(f"{pid:x}", T, "ritmelli.exe")
        pc.crash("0", T, "notepad.exe")
    assert [pid for _, pid, _ in pc.turn()] == [*range(200)]
    del pc.log[:400]
    turns = [[pid for _, pid, _ in pc.turn()] for _ in range(3)]
    assert turns == [[*range(200, 400)], [*range(400, 450)], []]


def test_a_crash_says_which_program_it_was_and_a_task_apart(pc: PC) -> None:
    pc.turn()
    for account in (PERSON, None, SYSTEM):
        pc.crash("1", T, "ritmelli.exe", folder="D:", account=account)
    pc.crash("2", T, "audiodg.exe", folder="D:", account=SYSTEM)
    for name in ("ffmpeg.exe", "deno.exe", "notepad.exe"):
        for folder in (rf"{APP}\_internal\bin".upper(), f"{APP}2"):
            pc.crash("3", T, name, APP, folder=folder)
    for name in ("ffmpeg.exe", "ritmelli.exe"):
        texts = (name, *[""] * 5, "c0000005", "", "4")
        pc.log.append(Logged(len(pc.log) + 1, T, None, texts))
    named = [("app", 1, True)] * 2 + [("system", 1, True), ("filter", 2, False)]
    named += [("ffmpeg", 3, False), ("deno", 3, False), ("app", 4, True)]
    assert pc.turn() == named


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
