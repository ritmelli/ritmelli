import json
import os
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

MINE, NEWER = ({"versao": each} for each in ("1.2.0", "1.10.0"))
WRONG = client.failure(LookupError())


class Pc:
    """The folder of the update task, the version of the app, and the last bookmark."""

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

    def reads(self, name: str) -> list[float]:
        """That number of each updater.failing it tells, in a read and one more, which
        does not parse the same state again."""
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


def test_a_failure_counts_its_days_from_the_first_one_since_a_round_went_well(
    pc: Pc,
) -> None:
    days, ready = list[list[float]](), {"estado": "pronta", "nova": NEWER}
    under_way = [(3.6, {"estado": "baixando"}), (3.7, {"estado": "instalando"})]
    broke_outside = [
        (3.8, {"estado": "instalando", **WRONG}),
        (3.9, {"estado": "baixando", "erro": "x"}),
    ]
    failures = [(1.0, WRONG), (3.5, WRONG), *under_way, *broke_outside, (4.0, WRONG)]
    setup_failed = {**ready, "falhas": {"1.10.0": 1}}
    offered_again = [(day, setup_failed) for day in (4.2, 4.4, 4.6)]
    clock_set_back = [(5.0, WRONG), (6.0, ready), (9.0, WRONG), (2.0, WRONG)]
    for day, state in [*failures, *offered_again, *clock_set_back, (4.5, WRONG)]:
        pc.round_ends(day, **state)
        days.append(pc.reads("days"))
    told = [[0], [2], [], [], [2], [2], [3], [3], [], [], [4]]
    assert days == [*told, [], [0], [0], [2]]


def test_a_bookmark_of_another_form_or_damaged_counts_from_the_round_it_reads(
    pc: Pc,
) -> None:
    pc.round_ends(9.0, **WRONG)
    pc.reads("days")
    assert isinstance(pc.bookmark, dict)
    damaged: list[Json] = [pc.bookmark["seen"], {"since": "x"}, {"since": 1.5}]
    for lost in damaged:
        pc.bookmark = lost
        assert pc.reads("days") == [0]


def test_what_failed_about_a_version_the_app_already_reached_is_past(pc: Pc) -> None:
    """Windows refuses to start a setup, which the person then runs by hand."""

    class Refusing(Fake):
        def launch(self, argv: Sequence[str]) -> int:
            raise OSError

    publish(NEW)
    refused, _ = run(pc.folder, Refusing())
    check, download = (
        {"fault": diagnostics.described(OSError(), each)}
        for each in ("check", "download")
    )
    gave_up = {"erro": "x", "falhas": {"1.1.0": 1, "1.10.0": 2, "1.2.0": 4}}
    faults = (check, WRONG, download, {"fault": refused["fault"]})
    again = {"estado": "pronta", "falhas": {"1.2.0": 1, "1.10.0": 1}}
    told = list[list[float]]()
    for nova in (MINE, {"versao": "1.11.0"}, None, NEWER):
        for left in (*(each | gave_up for each in faults), gave_up, again):
            pc.round_ends(len(told) + 1, nova=nova, **left)
            told.append(pc.reads("setups_failed"))
    reached = [[2], [2], [], [], [], []]
    not_tried, ahead = [[2]] * 5 + [[]], [[2]] * 5 + [[1]]
    assert told == [*reached, *not_tried, *not_tried, *ahead]
    pc.version = "1.10.0"
    one_more = {"nova": {"versao": "1.11.0"}, "falhas": {"1.10.0": 1, "1.11.0": 1}}
    pc.round_ends(len(told) + 1, estado="pronta", **one_more)
    assert pc.reads("setups_failed") == [1]


def test_a_setup_that_did_not_go_in_is_told_after_the_round_with_no_fault(
    pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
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
