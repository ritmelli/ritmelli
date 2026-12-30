import json
import os
from pathlib import Path

import pytest

from ritmelli.kernel import Event
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveTurned
from ritmelli.storage.saves_test import FILES, SETTINGS, save
from ritmelli.storage.shelf.downloaded_again_test import refuse
from ritmelli.storage.start import load


def put(file: Path, values: dict[str, Json], /) -> None:
    file.write_text(json.dumps({"version": 1, "values": values}), encoding="utf-8")


@pytest.fixture
def file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The settings of a run that opened them, where no wait takes time."""
    settings = tmp_path / SETTINGS
    settings.parent.mkdir()
    put(settings, {"mix.volume": 0.4})
    load((*FILES,), tmp_path)
    monkeypatch.setattr(disk.time, "sleep", list[float]().append)
    return settings


def test_the_last_file_a_failed_save_reads_tells_whether_its_choice_is_unsaved(
    file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def put_back(*_: object) -> None:
        put(file, {"mix.volume": 0.4})
        refuse()

    monkeypatch.setattr(os, "replace", put_back)
    turned: list[Event] = []
    for chosen, unsaved in ((0.35, True), (0.4, False)):
        put(file, {"mix.volume": 0.35})
        with pytest.raises(PermissionError, match="held by another program"):
            save("mix.volume", chosen, turned)
        assert turned[-1] == SaveTurned(SETTINGS, unsaved)
    assert len(turned) == 2


def test_a_save_that_goes_well_remembers_each_setting_it_wrote_and_no_other(
    file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    swap, turned = os.replace, list[Event]()
    put(file, {"mix.auto_level": False, "voice.used": "robot"})
    save("mix.volume", 0.35, turned)
    monkeypatch.setattr(Path, "read_text", refuse)
    for name, value in (("mix.auto_level", False), ("voice.used", "robot")):
        assert turned == []
        monkeypatch.setattr(os, "replace", refuse)
        with pytest.raises(PermissionError, match="held by another program"):
            save(name, value, turned)
        monkeypatch.setattr(os, "replace", swap)
        save("mix.volume", 0.3, turned)
    assert turned == [SaveTurned(SETTINGS, True), SaveTurned(SETTINGS, False)]


@pytest.mark.parametrize(
    ("reading", "syncing", "changes", "waited"),
    [(0.0, 0.0, 0.0, 0.99), (0.005, 0.0, 0.0, 0.995), (0.0, 0.009, 0.6, 0.998)],
)
def test_the_reads_and_the_rewrites_of_a_save_count_in_the_second_it_can_wait(
    reading: float,
    syncing: float,
    changes: float,
    waited: float,
    file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now, read_text = -reading - syncing, Path.read_text

    def slept(seconds: float) -> None:
        nonlocal now
        now += seconds
        if now < changes:
            put(file, {"mix.new": now})

    def read(path: Path, encoding: str) -> str:
        nonlocal now
        now += reading
        return read_text(path, encoding)

    def synced(_: int) -> None:
        nonlocal now
        now += syncing

    monkeypatch.setattr(disk.time, "sleep", slept)
    monkeypatch.setattr(disk.time, "perf_counter", lambda: now)
    monkeypatch.setattr(Path, "read_text", read)
    monkeypatch.setattr(os, "fsync", synced)
    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(PermissionError, match="held by another program"):
        save("mix.volume", 0.5, [])
    assert round(now, 6) == waited


def test_a_rewrite_refused_halfway_is_written_whole_again_before_the_swap(
    file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fsync, left = os.fsync, list[dict[str, Json]]()

    def synced(descriptor: int) -> None:
        fsync(descriptor)
        if left:
            put(file, left.pop())
            if not left:
                os.ftruncate(descriptor, 0)
                refuse()

    monkeypatch.setattr(os, "fsync", synced)
    theirs: list[dict[str, Json]] = [{}, {"mix.auto_level": False}]
    for last in theirs:
        left[:] = [last, theirs[1]]
        save("mix.volume", 0.35, [])
        assert left == []
        values: Json = {**last, "mix.volume": 0.35}
        assert disk.read(file) == {"version": 1, "values": values}
