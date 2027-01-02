import json
import os
from itertools import count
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
    """The settings of a run that opened them, where nothing takes time."""
    settings = tmp_path / SETTINGS
    settings.parent.mkdir()
    put(settings, {"mix.volume": 0.4})
    load((*FILES,), tmp_path)
    monkeypatch.setattr(disk.time, "sleep", list[float]().append)
    monkeypatch.setattr(disk.time, "perf_counter", lambda: 0.0)
    return settings


def test_the_last_file_a_failed_save_reads_tells_whether_its_choice_is_unsaved(
    file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def put_back(*_: object) -> None:
        put(file, {**theirs, "mix.new": next(new)})
        refuse()

    monkeypatch.setattr(os, "replace", put_back)
    turned, new = list[Event](), count()
    for chosen, level in ((0.35, True), (0.4, False)):
        theirs: dict[str, Json] = {"mix.volume": 0.4, "mix.auto_level": level}
        put(file, {"mix.volume": 0.35})
        with pytest.raises(PermissionError, match="held by another program"):
            save("mix.volume", chosen, turned)
    assert turned == [SaveTurned(SETTINGS, True), SaveTurned(SETTINGS, False)]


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
    monkeypatch.setattr(os, "replace", refuse)
    for value in ("robot", None):
        with pytest.raises(PermissionError, match="held by another program"):
            save("voice.pedal_voice", value, turned)
    assert turned == [SaveTurned(SETTINGS, True), SaveTurned(SETTINGS, False)] * 2


def test_the_reads_and_the_rewrites_of_a_save_count_in_the_second_it_can_wait(
    file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now, read_text = -0.014, Path.read_text

    def slept(seconds: float) -> None:
        nonlocal now
        now += seconds
        if now < 0.4:
            put(file, {"mix.new": now})

    def read(path: Path, encoding: str) -> str:
        nonlocal now
        now += 0.005
        return read_text(path, encoding)

    def synced(_: int) -> None:
        nonlocal now
        now += 0.009
        if 0.01 < now < 0.2:
            refuse()

    monkeypatch.setattr(disk.time, "sleep", slept)
    monkeypatch.setattr(disk.time, "perf_counter", lambda: now)
    monkeypatch.setattr(Path, "read_text", read)
    monkeypatch.setattr(os, "fsync", synced)
    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(PermissionError, match="held by another program"):
        save("mix.volume", 0.5, [])
    assert -0.005 < round(disk.TRIES * disk.STEP - now, 6) <= disk.STEP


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


@pytest.mark.parametrize(
    ("error", "writes"),
    [
        (PermissionError(13, "The write failed"), disk.TRIES),
        (OSError(28, "The write failed"), 2),
    ],
)
def test_a_rewrite_refused_to_the_end_or_out_of_room_fails_the_save_with_its_own_error(
    error: OSError, writes: float, file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    synced: list[int] = []

    def changed_once_then_failed(descriptor: int) -> None:
        synced.append(descriptor)
        put(file, {"mix.auto_level": False})
        if len(synced) > 1:
            raise error

    monkeypatch.setattr(os, "fsync", changed_once_then_failed)
    with pytest.raises(type(error), match="The write failed"):
        save("mix.volume", 0.35, [])
    assert len(synced) == writes
