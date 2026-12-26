import json
import math
import os
from pathlib import Path
from threading import Event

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
from ritmelli.update.client_test import NEW, NEXT, PID, VERSION, Fake, publish, run

MINE, NEWER = ({"versao": each} for each in ("1.2.0", "1.10.0"))
WRONG = client.failure(LookupError())


class Pc:
    """The folder of the update task, the version of the app, how many states the
    reader parsed, and its last bookmark."""

    def __init__(self, app: Path, recorded: Told, /) -> None:
        self.opening, self.recorded = Opening(app, Event()), recorded
        self.folder = app / UPDATE_FOLDER
        self.folder.mkdir()
        self.version, self.parsed = "1.2.0", 0
        self.bookmark: Json = None

    def build(self) -> Build:
        self.parsed += 1
        return Build(self.version, "", "production")

    def round_ends(self, day: float, **state: object) -> None:
        file = self.folder / run_state.NAME
        told = {"estado": "parado", "quando": str(day), **state}
        file.write_text(json.dumps(told), "utf-8")
        os.utime(file, (0, day * 86400))

    def reads(self, name: str) -> list[float]:
        """That number of each updater.failing it tells, in a read and one more."""
        self.recorded.clear()
        self.parsed = 0
        for _ in range(2):
            self.bookmark = readers["updater"](self.opening, self.bookmark)
        assert self.parsed == 1
        failing = [each for each in self.recorded if each["kind"] == "reason"]
        assert {each["code"] for each in failing} <= {"updater.failing"}
        return [each["numbers"][name] for each in failing]


@pytest.fixture
def pc(tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch) -> Pc:
    monkeypatch.setattr(calls, "AGAIN_S", 0.0)
    fresh = Pc(tmp_path, recorded)
    monkeypatch.setattr(updater, "build", fresh.build)
    return fresh


def failed(where: str) -> dict[str, object]:
    """What an error with no text leaves."""
    return {"erro": "", "fault": diagnostics.described(OSError(), where)}


def test_a_failure_counts_its_days_from_the_first_one_since_a_round_went_well(
    pc: Pc,
) -> None:
    days, ready = list[list[float]](), {"estado": "pronta", "nova": NEWER}
    under_way = [(3.6, {"estado": "baixando"}), (3.7, {"estado": "instalando"})]
    failures = [(1.0, WRONG), (3.5, WRONG), *under_way, (4.0, WRONG)]
    clock_set_back = [(9.0, WRONG), (2.0, WRONG), (4.5, WRONG)]
    for day, state in [*failures, (5.0, ready), *clock_set_back]:
        pc.round_ends(day, **state)
        days.append(pc.reads("days"))
    assert days == [[0], [2], [], [], [3], [], [0], [0], [2]]


def test_a_bookmark_of_another_form_or_damaged_counts_from_the_round_it_reads(
    pc: Pc,
) -> None:
    pc.round_ends(9.0, **WRONG)
    pc.reads("days")
    assert isinstance(pc.bookmark, dict)
    forms: list[Json] = [pc.bookmark["seen"], 5, []]
    times: list[Json] = ["x", None, 1.5, math.nan, math.inf, -math.inf]
    for lost in (*forms, *({"since": each} for each in times)):
        pc.bookmark = lost
        assert pc.reads("days") == [0]


def test_what_failed_about_a_version_the_app_already_reached_is_past(pc: Pc) -> None:
    gave_up = {"erro": "x", "falhas": {"1.1.0": 1, "1.10.0": 2, "1.2.0": 4}}
    again = {"estado": "pronta", "falhas": {"1.2.0": 1, "1.10.0": 1}}
    told = list[list[float]]()
    for nova in (MINE, NEWER, {"versao": "1.11.0"}, None):
        for left in (failed("check"), failed("download"), gave_up, again):
            pc.round_ends(len(told) + 1, nova=nova, **left)
            told.append(pc.reads("setups_failed"))
    reached, ahead = [[0], [], [], []], [[0], [0], [2], [1]]
    not_tried, unnamed = [[0], [0], [2], []], [[0], [0], [2], []]
    assert told == [*reached, *ahead, *not_tried, *unnamed]


def test_a_setup_that_did_not_go_in_is_told_after_the_round_with_no_fault(
    pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It changed after its check, then ended without its version, twice."""

    class Swapping(Fake):
        def app_open(self) -> bool:
            (pc.folder / f"Ritmelli-{NEXT}-setup.exe").write_bytes(b"")
            return False

    pc.version = VERSION
    monkeypatch.setattr(client, "CLOSE_WAIT_S", 0.0)
    publish(NEXT)
    run(pc.folder, Swapping())
    told, kinds = [pc.reads("setups_failed")], [each["kind"] for each in pc.recorded]
    publish(NEW)
    for _ in range(2):
        started = {"estado": "instalando", "pid": PID, "versao": NEW}
        run_state.write(pc.folder, started)
        run(pc.folder, Fake(open=True))
        told.append(pc.reads("setups_failed"))
        kinds += [each["kind"] for each in pc.recorded]
    assert (told, kinds) == ([[0], [1], [2]], ["reason"] * 3)
