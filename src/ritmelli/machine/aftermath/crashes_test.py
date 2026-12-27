import json
from collections.abc import Iterator
from pathlib import Path
from threading import Event

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath import crashes
from ritmelli.machine.aftermath.readers import Opening, readers
from ritmelli.machine.windows_log import Logged
from ritmelli.machine.windows_log_test import Wevtapi, read, xml
from ritmelli.reports.allowlist_test import SECRETS

T = 1_798_000_000.0


class PC:
    """Events oldest first, with one more text after the pid on each crash."""

    def __init__(self, recorded: Told, patch: pytest.MonkeyPatch) -> None:
        self.log, self.recorded, self.bookmark = list[Logged](), recorded, "null"
        self.windows: Wevtapi | None = None
        patch.setattr(crashes.windows_log, "events", self.events)

    def events(self, source: str, number: int, stopped: Event) -> Iterator[Logged]:
        assert (source, number, stopped.is_set()) == ("Application Error", 1000, False)
        yield from read(self.windows, stopped) if self.windows else reversed(self.log)

    def crash(self, pid: str, at: float, name: str, others: str = "") -> None:
        about = (others, pid, *[others] * len(self.log))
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
    for _ in range(3):
        pc.crash("0x6", T - 60, "ritmelli.exe")
    assert [pc.turn(), pc.turn()] == [[("app", 6, True)] * 3, []]


def test_retry_after_a_render_error(pc: PC) -> None:
    data = "<Data>ritmelli.exe</Data>" + "<Data/>" * 5 + "<Data>c0000005</Data><Data/>"
    pc.windows = log = Wevtapi(xml(10, data + "<Data>a</Data>"))
    assert pc.turn() == []
    log.told.update({2: None, 3: xml(12, data + "<Data>c</Data>")})
    with pytest.raises(OSError, match=r"^5$"):
        pc.turn()
    assert pc.recorded == []
    log.told[2] = xml(11, data + "<Data>b</Data>")
    assert [pc.turn(), pc.turn()] == [[("app", 11, True), ("app", 12, True)], []]


def test_a_damaged_bookmark_starts_the_reader_from_now_on(pc: PC) -> None:
    pc.crash("0x1", 2 * T, "ritmelli.exe")
    assert pc.turn() == []
    record, at, total = json.loads(pc.bookmark)
    numbers: list[Json] = [[0, at, total], [record, -5.0, total]]
    for damaged in (*numbers, [str(record), at, total], [record, str(at), total], 7):
        pc.bookmark = json.dumps(damaged)
        assert pc.turn() == [], damaged
        pc.crash("0x9", T - 9, "ritmelli.exe")
        assert pc.turn() == [("app", 9, True)], damaged


def test_no_event_text_gets_out(pc: PC, capsys: pytest.CaptureFixture[str]) -> None:
    pc.turn()
    for secret in SECRETS:
        for pid, name in (("1", "audiodg.exe"), ("2", "ritmelli.exe"), ("3", secret)):
            pc.crash(pid, T, name, secret)
        for texts in (("ritmelli.exe", *[secret] * 14), ("x",)):
            pc.log.append(Logged(len(pc.log) + 1, T, texts))
    assert pc.turn() == [("filter", 1, False), ("app", 2, True)] * len(SECRETS)
    everything = f"{pc.recorded}{pc.bookmark}{capsys.readouterr()}"
    assert not [secret for secret in SECRETS if secret in everything]
