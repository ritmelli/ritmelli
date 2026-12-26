import json
from collections.abc import Iterator
from pathlib import Path
from threading import Event

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.kernel.codec import Json
from ritmelli.machine import windows_log
from ritmelli.machine.aftermath import crashes
from ritmelli.machine.aftermath.readers import Opening, readers
from ritmelli.machine.windows_log import Logged
from ritmelli.reports.allowlist_test import SECRETS

T = 1_798_000_000.0


class PC:
    """Its clock, its event log, the oldest event first, and what the reader told."""

    def __init__(self, recorded: Told, patch: pytest.MonkeyPatch) -> None:
        self.log, self.recorded, self.bookmark = list[Logged](), recorded, "null"
        patch.setattr(crashes.time, "time", lambda: T)
        patch.setattr(windows_log, "events", self.events)

    def events(self, source: str, number: int, stopped: Event) -> Iterator[Logged]:
        assert (source, number, stopped.is_set()) == ("Application Error", 1000, False)
        yield from reversed(self.log)

    def crash(self, pid: str, at: float, name: str, others: str = "") -> None:
        about = (others, pid, *[others] * 6)
        texts = (name, *[others] * 5, "c0000005", *about)
        self.log.append(Logged(len(self.log) + 1, at, texts))

    def turn(self) -> list[tuple[str, int, bool]]:
        """The app opens and the reader has one turn. Gives the crashes it told."""
        self.recorded.clear()
        opening = Opening(Path(), Event())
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
    pc.crash("0x2134", T - 9, "ritmelli.exe")
    pc.crash("2d84", T + 9, "AUDIODG.EXE")
    pc.crash("0x3", T + 9, "notepad.exe")
    assert pc.turn() == [("app", 0x2134, True), ("filter", 0x2D84, False)]
    assert [each["numbers"]["exception"] for each in pc.recorded] == [0xC0000005] * 2
    assert pc.turn() == []
    pc.log.clear()
    assert pc.turn() == []
    pc.crash("0x4", T + 10, "audiodg.exe")
    assert [pc.turn(), pc.turn()] == [[("filter", 4, False)], []]


def test_a_damaged_bookmark_neither_stops_the_reader_nor_tells_all_the_log(
    pc: PC,
) -> None:
    pc.crash("0x1", T + 9, "ritmelli.exe")
    assert pc.turn() == []
    record, at, total = json.loads(pc.bookmark)
    others: list[Json] = [[10**30, at, total], [0, at, total], [record, -5.0, total]]
    for damaged in (*others, [record, 1, total], [str(record), at, total], 7, {}):
        pc.bookmark = json.dumps(damaged)
        assert pc.turn() == [], damaged
        pc.crash("0x9", T - 9, "ritmelli.exe")
        assert pc.turn() == [("app", 9, True)], damaged


def test_no_text_of_an_event_gets_out(
    pc: PC, capsys: pytest.CaptureFixture[str]
) -> None:
    pc.turn()
    for secret in SECRETS:
        for pid, name in (("1", "audiodg.exe"), ("2", "ritmelli.exe"), ("3", secret)):
            pc.crash(pid, T, name, secret)
        for texts in ((secret,) * 15, ("ritmelli.exe", *[secret] * 14), ("x",)):
            pc.log.append(Logged(len(pc.log) + 1, T, texts))
    assert pc.turn() == [("filter", 1, False), ("app", 2, True)] * len(SECRETS)
    everything = f"{pc.recorded}{pc.bookmark}{capsys.readouterr()}"
    assert not [secret for secret in SECRETS if secret in everything]
