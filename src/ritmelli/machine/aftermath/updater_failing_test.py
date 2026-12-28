import json
import os
import tempfile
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
from ritmelli.update.client_test import PID, VERSION, Fake, publish, run

VERSIONS = "1.1.0", "1.2.0", "1.10.0", "1.11.0"
OLDER, MINE, NEWER, NEWEST = ({"versao": each} for each in VERSIONS)
WRONG = client.failure(LookupError())
CHECK = diagnostics.described(OSError(), "check")
DOWNLOAD = diagnostics.described(OSError(), "download")


class Pc:
    def __init__(self, app: Path, recorded: Told, /) -> None:
        self.opening, self.recorded = Opening(app, Event()), recorded
        self.folder = app / UPDATE_FOLDER
        self.folder.mkdir()
        self.version = "1.2.0"
        self.bookmark: Json = None

    def read(self, day: float | None, key: str = "days", /, **raw: object) -> list[int]:
        if day is not None:
            file = self.folder / run_state.NAME
            data = {"estado": "parado", **raw, "quando": str(day)}
            file.write_text(json.dumps(data), "utf-8")
            os.utime(file, (0, day * 86400))
        self.recorded.clear()
        with mock.patch.object(json, "loads", wraps=json.loads) as parsed:
            for _ in range(2):
                self.bookmark = readers["updater"](self.opening, self.bookmark)
        assert parsed.call_count == (0 if day is None else 1)
        failing = [each for each in self.recorded if each["kind"] == "reason"]
        assert {each["code"] for each in failing} <= {"updater.failing"}
        return [each["numbers"][key] for each in failing]


@pytest.fixture
def pc(tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch) -> Pc:
    monkeypatch.setattr(calls, "AGAIN_S", 0.0)
    app = Pc(tmp_path, recorded)
    monkeypatch.setattr(updater, "build", lambda: Build(app.version, "", "production"))
    return app


def unwritten(folder: Path, writes: int) -> object:
    """The fault of a real round that could not write the state, after some writes."""
    answers = [*[mock.DEFAULT] * writes, OSError(28, "x"), *[mock.DEFAULT] * 5]
    makes = mock.Mock(wraps=tempfile.mkstemp, side_effect=answers)
    with mock.patch.object(tempfile, "mkstemp", makes):
        return run(folder)[0]["fault"]


def test_days_since_the_first_failure_after_a_good_round(pc: Pc) -> None:
    assert [pc.read(day, **WRONG) for day in (1, 3.5)] == [[0], [2]]
    assert pc.read(3.6, estado="baixando") == pc.read(3.7, estado="instalando") == []
    assert pc.read(3.9, estado="baixando", erro="x") == [2]
    failed = {"1.10.0": 1}
    ready = {"estado": "pronta", "nova": NEWER}
    assert [pc.read(d, **ready, falhas=failed) for d in (4.2, 4.4)] == [[3], []]
    assert pc.read(5, **WRONG, falhas=failed) == [4]
    assert pc.read(6, estado="pronta", nova=NEWEST, falhas=failed) == []
    assert [pc.read(d, **WRONG, falhas=failed) for d in (9, 2, 4.5)] == [[0], [0], [2]]
    for day, nova in ((6, MINE), (8, OLDER)):
        assert pc.read(day, estado="instalando", nova=nova, falhas=failed) == []
        assert pc.read(day + 0.5, **WRONG, falhas=failed) == [0]
    failed["1.2.0"] = 1
    assert pc.read(9, estado="pronta", nova=MINE, falhas=failed) == []
    boundary = (10.5, 11.5 - 1 / 86400, 11.5)
    assert [pc.read(d, **WRONG, falhas=failed) for d in boundary] == [[0], [0], [1]]
    assert pc.read(12.5, estado="instalando", **WRONG, falhas=failed) == [2]
    both = [(each["process"], each.get("where"), each["opens"]) for each in pc.recorded]
    assert both == [("updater", "round", True), ("app", None, False)]
    assert pc.read(14, **WRONG, falhas={}) == [0]


def test_installing_the_offer_by_hand_ends_the_streak(pc: Pc) -> None:
    offer = {"versao": "1.10.1", "tamanho": 5}
    for install in ("1.10.0", "1.10.1", "1.11.0", "1.12.0"):
        pc.version, pc.bookmark = "1.2.0", None
        if install == "1.12.0":
            reported, new = {"1.13.0": 1}, {"1.10.0": 1, "1.11.0": 1, "1.10.1": 1}
            assert pc.read(0.25, nova=None, falhas=reported) == [0]
            assert pc.read(0.5, nova=None, falhas=reported) == []
            left: dict[str, object] = {"nova": None, "falhas": reported | new}
            assert pc.read(1, **left) == [0]
            pc.version = "1.10.1"
            assert pc.read(2, **left, erro="x", fault=CHECK) == [1]
        else:
            left = {"nova": offer, "falhas": {"1.11.0": 1}}
            assert pc.read(1, **left, erro="x", fault=DOWNLOAD) == [0]
        pc.version, since = install, 1 if install == "1.10.0" else 4
        if install != "1.11.0":
            assert pc.read(None) == [] and not pc.recorded
            assert isinstance(pc.bookmark, dict) and pc.bookmark["setups"]
            assert ("since" in pc.bookmark) == (since == 1)
        for day in (4, 5):
            assert pc.read(day, **left, erro="x", fault=CHECK) == [day - since]


def test_a_damaged_or_old_bookmark_starts_again(pc: Pc) -> None:
    left = {**WRONG, "falhas": {"1.10.0": 1, "1.11.0": True}}
    assert pc.read(9, "setups_failed", **left) == [1]
    assert isinstance(pc.bookmark, dict)
    seen, counts = pc.bookmark.pop("seen"), [[1, 10, 0, 1]]
    told = {"since": 9 * 86400, "setups": counts, "observed": counts}
    assert pc.bookmark == {**told, "offer": [1, 10, 0]}
    old: Json = {"since": 86400, "setups": [[1, 10, 0, 2]]}
    damaged: list[Json] = [seen, *({"since": each} for each in ("x", 1.5, True))]
    unread: list[Json] = [5, [5], [[]], [[1, 10, 0, "x"]]]
    for pc.bookmark in [old, *damaged, *({"setups": each} for each in unread)]:
        assert pc.read(9, **left) == [0]


def test_what_failed_about_a_version_the_app_already_reached_is_past(pc: Pc) -> None:
    publish()
    unasked = unwritten(pc.folder, 0)
    with mock.patch.object(Fake, "launch", side_effect=OSError):
        refused = run(pc.folder)[0]["fault"]
    started = unwritten(pc.folder, 2)
    run_state.write(pc.folder, {"pid": PID})
    with mock.patch.object(Fake, "alive", side_effect=OSError):
        unseen = run(pc.folder)[0]["fault"]
    counts = {"1.1.0": 1, "1.10.0": 2, "1.2.0": 4}
    left = {"nova": MINE, "falhas": counts, "erro": "x"}
    faults = (CHECK, "check"), (unasked, "download")
    for fault, where in (*faults, (unseen, "round"), (started, "round")):
        assert pc.read(1, "setups_failed", **left, fault=fault) == [2]
        found, _ = pc.recorded
        assert (found["process"], found["where"]) == ("updater", where)
        assert found["fault"]["type"] == "OSError"
    for fault in (DOWNLOAD, refused, None):
        assert pc.read(2, **left, fault=fault) == [] and not pc.recorded
    for nova in (OLDER, NEWEST, None, NEWER):
        state = {**left, "nova": nova, "fault": DOWNLOAD}
        assert pc.read(3, "setups_failed", **state) == ([] if nova == OLDER else [2])
    pc.version = "1.10.0"
    one_more = {"nova": NEWEST, "falhas": {"1.10.0": 1, "1.11.0": 1}}
    assert pc.read(4, "setups_failed", estado="pronta", **one_more) == [1]
    past = {"nova": NEWER, "erro": "x", "falhas": {"1.11.0": 2}, "fault": DOWNLOAD}
    assert (pc.read(5, "setups_failed", **past), len(pc.recorded)) == ([2], 1)


def test_each_failed_setup_is_told_once_even_if_the_offer_changes(pc: Pc) -> None:
    def ready(day: int, left: dict[str, int]) -> list[int]:
        return pc.read(day, "setups_failed", estado="pronta", nova=NEWEST, falhas=left)

    older, newer = ("1.10.0",), ("1.11.0",) * 3
    cases = (3, newer + older), (4, older * 3 + newer), (4, newer + older * 3)
    for index, (total, offers) in enumerate(cases):
        folder = pc.folder / str(index)
        for offer in (*offers, VERSION):
            publish(offer)
            run(folder)
        assert pc.read(4, "setups_failed", **run_state.read(folder)) == [total]
        publish("1.11.0")
        withdrawn, abandoned = pc.bookmark, run(folder)[0]
        pc.version = "1.10.0"
        assert pc.read(5, "setups_failed", **abandoned) == [2]
        pc.version, pc.bookmark = "1.11.0", withdrawn
        assert pc.read(5, **abandoned) == [] and not pc.recorded
        assert pc.read(6, **abandoned, fault=CHECK) == [0]
        pc.version, pc.bookmark = "1.2.0", None
    first, both = {"1.2.0": 1, "1.10.0": 1}, {"1.2.0": 1, "1.10.0": 2, "1.11.0": 1}
    again, twice = {"1.2.0": 1, "1.11.0": 1}, {**both, "1.11.0": 2}
    assert ready(1, first) == [1]
    assert pc.read(2, estado="baixando", nova=NEWEST, falhas=both) == []
    assert ready(3, both) == [3]
    pc.version = "1.10.0"
    assert ready(4, both) == pc.read(5, nova=None, falhas=both) == ready(6, both) == []
    assert ready(7, twice) == [2]
    pc.version = "1.2.0"
    assert [ready(8, twice), ready(9, both), ready(10, twice)] == [[], [3], [4]]
    assert pc.read(11, estado="instalando", nova=NEWEST, falhas={}) == []
    assert ready(12, again) == [1]
    pc.version = "1.1.0"
    assert ready(13, again) == [2]
    assert pc.recorded[-1]["numbers"]["days"] == 1
    pc.version, pc.bookmark = VERSION, None
    assert pc.read(14, estado="instalando", nova=NEWER, falhas={"1.11.0": 1}) == []
    pc.version = "1.10.0"
    assert pc.read(None, "setups_failed") == [1]
    assert pc.recorded[-1]["numbers"]["days"] == 0
    assert isinstance(pc.bookmark, dict) and pc.bookmark["offer"] == [1, 11, 0]


def test_setups_without_a_fault(pc: Pc, monkeypatch: pytest.MonkeyPatch) -> None:
    version, swapping = "1.10.0", Fake()
    setup = pc.folder / f"Ritmelli-{version}-setup.exe"
    monkeypatch.setattr(swapping, "app_open", lambda: bool(setup.write_bytes(b"")))
    pc.version = VERSION
    monkeypatch.setattr(client, "CLOSE_WAIT_S", 0.0)
    publish(version)
    ended = {"estado": "instalando", "pid": PID, "versao": version}
    both = {"1.9.0": 1, version: 1}
    for day, before in enumerate(({}, ended, {}, {**ended, "falhas": both})):
        run_state.write(pc.folder, before)
        left, _ = run(pc.folder, Fake(open=True) if day else swapping)
        assert pc.read(day, "setups_failed", **left) == [[0], [1], [], [3]][day]
        assert all(each["kind"] == "reason" for each in pc.recorded)
    given_up, twice = pc.bookmark, run_state.read(pc.folder)
    publish(VERSION)
    assert pc.read(4, **run(pc.folder)[0]) == []
    withdrawn = pc.bookmark
    publish(version)
    abandoned = run(pc.folder)[0]
    assert pc.read(5, **abandoned, fault=CHECK) == [0]
    assert isinstance(pc.bookmark, dict) and "offer" not in pc.bookmark
    for early in (False, True):
        pc.version, pc.bookmark = version if early else VERSION, withdrawn
        assert pc.read(5, **abandoned) == ([] if early else [0])
        pc.version = version
        assert [pc.read(d, **abandoned, fault=CHECK) for d in (8, 9)] == [[0], [1]]
    ready = {"nova": NEWER, "estado": "pronta", "falhas": {version: 1}}
    pc.version, pc.bookmark = "1.2.0", None
    assert pc.read(1, **ready) == [0]
    assert pc.read(3, estado="instalando", nova=NEWEST, falhas={version: 2}) == []
    installing, pc.bookmark = pc.bookmark, None
    assert pc.read(1, nova=NEWER, estado="pronta", falhas=both) == [0]
    for before in (pc.bookmark, installing, given_up):
        pc.version, pc.bookmark = "1.9.0", before
        assert pc.read(6, **ready) == [0]
        assert pc.recorded[-1]["numbers"]["setups_failed"] == 1
        assert pc.read(7, **ready) == []
        assert pc.read(8, **twice) == [2]
        assert pc.recorded[-1]["numbers"]["setups_failed"] == 2
