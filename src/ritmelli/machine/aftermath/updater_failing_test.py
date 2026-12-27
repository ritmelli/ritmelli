import json
import os
import tempfile
from collections.abc import Sequence
from pathlib import Path
from threading import Event
from unittest import mock

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics import calls
from ritmelli.diagnostics.calls_test import Told
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath import updater
from ritmelli.machine.aftermath.readers import Opening, readers
from ritmelli.machine.build import Build
from ritmelli.machine.installed import UPDATE_FOLDER
from ritmelli.update import client, run_state
from ritmelli.update.client_test import NEW, PID, VERSION, Fake, publish, run

OLDER, MINE, NEWER, NEWEST = (
    {"versao": each} for each in ("1.1.0", "1.2.0", "1.10.0", "1.11.0")
)
WRONG = client.failure(LookupError())


class Pc:
    def __init__(self, app: Path, recorded: Told, /) -> None:
        self.opening, self.recorded = Opening(app, Event()), recorded
        self.folder = app / UPDATE_FOLDER
        self.folder.mkdir()
        self.version = "1.2.0"
        self.bookmark: Json = None

    def build(self) -> Build:
        return Build(self.version, "", "production")

    def round_ends(self, day: float, **state: object) -> None:
        file = self.folder / run_state.NAME
        told = {"estado": "parado", **state, "quando": str(day)}
        file.write_text(json.dumps(told), "utf-8")
        os.utime(file, (0, day * 86400))

    def read_days(self, day: float, **state: object) -> list[float]:
        self.round_ends(day, **state)
        return self.reads("days")

    def reads(self, name: str) -> list[float]:
        """One number per failure across two reads of a new state."""
        self.recorded.clear()
        with mock.patch.object(json, "loads", wraps=json.loads) as parsed:
            for _ in range(2):
                self.bookmark = readers["updater"](self.opening, self.bookmark)
        assert parsed.call_count == 1
        failing = [each for each in self.recorded if each["kind"] == "reason"]
        assert {each["code"] for each in failing} <= {"updater.failing"}
        return [each["numbers"][name] for each in failing]


@pytest.fixture
def pc(tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch) -> Pc:
    monkeypatch.setattr(calls, "AGAIN_S", 0.0)
    fresh = Pc(tmp_path, recorded)
    monkeypatch.setattr(updater, "build", fresh.build)
    return fresh


def unwritten(folder: Path, writes: int) -> object:
    """The fault of a real round that could not write the state, after some writes."""
    answers = [*[mock.DEFAULT] * writes, OSError(28, "x"), *[mock.DEFAULT] * 5]
    makes = mock.Mock(wraps=tempfile.mkstemp, side_effect=answers)
    with mock.patch.object(tempfile, "mkstemp", makes):
        left, _ = run(folder)
    return left["fault"]


def test_days_since_the_first_failure_after_a_good_round(pc: Pc) -> None:
    ready = {"estado": "pronta", "nova": NEWER}
    under_way = [(3.6, {"estado": "baixando"}), (3.7, {"estado": "instalando"})]
    broke_outside = (3.9, {"estado": "baixando", "erro": "x"})
    failures = [(1.0, WRONG), (3.5, WRONG), *under_way, broke_outside]
    setup_failed = {**ready, "falhas": {"1.10.0": 1}}
    offered_again = [(4.2, setup_failed), (4.4, setup_failed)]
    clock_set_back = [(5.0, WRONG), (6.0, ready), (9.0, WRONG), (2.0, WRONG)]
    went_in = {"estado": "instalando", "nova": MINE}
    later = [
        (4.5, WRONG),
        (6.0, went_in),
        (6.5, WRONG),
        (8.0, {**went_in, "nova": OLDER}),
        (8.5, WRONG),
        (9.0, {"estado": "pronta", "nova": MINE, "falhas": {"1.2.0": 1}}),
    ]
    later += [(day, WRONG) for day in (10.5, 11.5 - 1 / 86400, 11.5)]
    rounds = [*failures, *offered_again, *clock_set_back, *later]
    days = [pc.read_days(day, **state) for day, state in rounds]
    told = [[0], [2], [], [], [2], [3], [], [4]]
    started_again = [[], [0], [], [0], [], [0]]
    assert days == [*told, [], [0], [0], [2], *started_again, [0], [1]]
    assert pc.read_days(12.5, estado="instalando", **WRONG) == [2]
    both = [(each["process"], each.get("where"), each["opens"]) for each in pc.recorded]
    assert both == [("updater", "round", True), ("app", None, False)]


def test_installing_the_offer_by_hand_ends_the_streak(pc: Pc) -> None:
    offer = {"versao": "1.10.1", "tamanho": 5}
    check = diagnostics.described(OSError(), "check")
    download = diagnostics.described(OSError(), "download")
    for install in ("1.10.0", "1.10.1", "1.11.0", "1.12.0"):
        pc.version, pc.bookmark = "1.2.0", None
        left: dict[str, object] = {"nova": offer, "falhas": {"1.11.0": 1}}
        if install == "1.12.0":
            reported, new = {"1.13.0": 1}, {"1.10.0": 1, "1.11.0": 1, "1.10.1": 1}
            assert pc.read_days(0.25, nova=None, falhas=reported) == [0]
            assert pc.read_days(0.5, nova=None, falhas=reported) == []
            left = {"nova": None, "falhas": reported | new}
            assert pc.read_days(1, **left) == [0]
            pc.version = "1.10.1"
            assert pc.read_days(2, **left, erro="x", fault=check) == [1]
        else:
            assert pc.read_days(1, **left, erro="x", fault=download) == [0]
        pc.version, since = install, 1 if install == "1.10.0" else 4
        if install != "1.11.0":
            pc.recorded.clear()
            with mock.patch.object(json, "loads", side_effect=AssertionError):
                pc.bookmark = readers["updater"](pc.opening, pc.bookmark)
            assert not pc.recorded
            assert isinstance(pc.bookmark, dict) and pc.bookmark["setups"]
            assert ("since" in pc.bookmark) == (since == 1)
        for day in (4, 5):
            assert pc.read_days(day, **left, erro="x", fault=check) == [day - since]


def test_a_damaged_or_old_bookmark_starts_again(pc: Pc) -> None:
    pc.read_days(9.0, **WRONG, falhas={"1.10.0": 1})
    assert isinstance(pc.bookmark, dict)
    seen, since = pc.bookmark["seen"], 9 * 86400
    told = {"seen": seen, "since": since, "setups": [[1, 10, 0, 1]]}
    assert pc.bookmark == {**told, "offer": [1, 10, 0]}
    damaged: list[Json] = [seen, *({"since": each} for each in ("x", 1.5, True))]
    unread: list[Json] = [5, [5], [[]], [[1, 10, 0, "x"]]]
    for lost in [*damaged, *({"setups": each} for each in unread)]:
        pc.bookmark = lost
        assert pc.reads("days") == [0]


def test_what_failed_about_a_version_the_app_already_reached_is_past(pc: Pc) -> None:
    """Windows refuses to start a setup, which the person then runs by hand."""

    class Refusing(Fake):
        def alive(self, pid: int) -> bool:
            raise OSError

        def launch(self, argv: Sequence[str]) -> int:
            raise OSError

    publish(NEW)
    unasked = unwritten(pc.folder, 0)
    refused, _ = run(pc.folder, Refusing())
    started = unwritten(pc.folder, 2)
    run_state.write(pc.folder, {"pid": PID})
    unseen = run(pc.folder, Refusing())[0]["fault"]
    check, download = (
        {"fault": diagnostics.described(OSError(), each)}
        for each in ("check", "download")
    )
    gave_up = {"erro": "x", "falhas": {"1.1.0": 1, "1.10.0": 2, "1.2.0": 4}}
    no_version = (check, {"fault": unseen}, {"fault": unasked}, {"fault": started})
    faults = (*no_version, download, {"fault": refused["fault"]})
    again = {"estado": "pronta", "falhas": {"1.2.0": 1, "1.10.0": 1}}
    told = list[list[float]]()
    for nova in (MINE, OLDER, NEWEST, None, NEWER):
        for left in (*(each | gave_up for each in faults), gave_up, again):
            pc.round_ends(len(told) + 1, nova=nova, **left)
            told.append(pc.reads("setups_failed"))
            assert bool(pc.recorded) == bool(told[-1])
    reached, ahead = [[2]] * 4 + [[]] * 4, [[2]] * 7 + [[]]
    assert told == reached * 2 + ahead * 3
    pc.version = "1.10.0"
    one_more = {"nova": NEWEST, "falhas": {"1.10.0": 1, "1.11.0": 1}}
    pc.round_ends(len(told) + 1, estado="pronta", **one_more)
    assert pc.reads("setups_failed") == [1]
    pc.round_ends(len(told) + 2, nova=NEWER, erro="x", falhas={"1.11.0": 2}, **download)
    assert (pc.reads("setups_failed"), len(pc.recorded)) == ([2], 1)


def test_each_failed_setup_is_told_once_even_if_the_offer_changes(pc: Pc) -> None:
    """The next version comes out before the round that finds it. The person installs a
    version by hand, or goes back to an old one. The server takes an offer back."""
    first, both = {"1.2.0": 1, "1.10.0": 1}, {"1.2.0": 1, "1.10.0": 2, "1.11.0": 1}
    again, twice = {"1.2.0": 1, "1.11.0": 1}, {**both, "1.11.0": 2}
    told = list[list[float]]()
    for version, estado, nova, falhas in (
        ("1.2.0", "pronta", NEWEST, first),
        ("1.2.0", "baixando", NEWEST, both),
        ("1.2.0", "pronta", NEWEST, both),
        ("1.10.0", "pronta", NEWEST, both),
        ("1.10.0", "parado", None, both),
        ("1.10.0", "pronta", NEWEST, both),
        ("1.10.0", "pronta", NEWEST, twice),
        ("1.2.0", "pronta", NEWEST, both),
        ("1.2.0", "pronta", NEWEST, twice),
        ("1.2.0", "instalando", NEWEST, {}),
        ("1.2.0", "pronta", NEWEST, again),
        ("1.1.0", "pronta", NEWEST, again),
    ):
        pc.version = version
        pc.round_ends(len(told) + 1, estado=estado, nova=nova, falhas=falhas)
        told.append(pc.reads("setups_failed"))
    assert told == [[1], [], [3], [], [], [], [2], [], [4], [], [1], [2]]
    assert pc.recorded[-1]["numbers"] == {"days": 5, "setups_failed": 2}


def test_setups_without_a_fault(pc: Pc, monkeypatch: pytest.MonkeyPatch) -> None:
    """It changed after its check, then ended without its version, twice. In between, a
    round only offers it again."""

    class Swapping(Fake):
        def app_open(self) -> bool:
            (pc.folder / f"Ritmelli-{NEW}-setup.exe").write_bytes(b"")
            return False

    pc.version = VERSION
    monkeypatch.setattr(client, "CLOSE_WAIT_S", 0.0)
    publish(NEW)
    ended = {"estado": "instalando", "pid": PID, "versao": NEW}
    told, kinds = list[list[float]](), list[str]()
    for day, before in enumerate(({}, ended, {}, ended)):
        run_state.write(pc.folder, before)
        left, _ = run(pc.folder, Fake(open=True) if day else Swapping())
        pc.round_ends(day, **left)
        told.append(pc.reads("setups_failed"))
        kinds += [each["kind"] for each in pc.recorded]
    assert (told, kinds) == ([[0], [1], [], [2]], ["reason"] * 3)
