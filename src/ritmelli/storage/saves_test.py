import json
import os
import random
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from dataclasses import replace
from itertools import count
from pathlib import Path
from typing import Any

import pytest

from ritmelli.features.library.on_save_turned import save_turned
from ritmelli.features.library.state import DownloadAsked, LibraryState, Record
from ritmelli.features.mix.state import MixState
from ritmelli.features.voice.state import VoiceState
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import AudioFile, SaveSettings, SaveShelf, SaveTurned
from ritmelli.storage.settings import run as settings
from ritmelli.storage.shelf import run as shelf
from ritmelli.storage.start import load

SHELF = "library/shelf.json"
SETTINGS = "library/settings.json"
FILES = {LibraryState: SHELF, MixState: SETTINGS, VoiceState: SETTINGS}
ONE = Record("r1", "One", None, None, None, None, "2000")
CHANGES: dict[str, tuple[type[Any], tuple[Any, ...]]] = {
    "library.shelf": (LibraryState, ((), (ONE,), (replace(ONE, title="Renamed"),))),
    "mix.volume": (MixState, (0.0, 0.5, MixState().volume)),
    "mix.auto_level": (MixState, (False, True)),
    "voice.used": (VoiceState, ("", "robot")),
    "voice.pedal_voice": (VoiceState, (None, "robot")),
}


def save(name: str, value: Any, turned: list[Event], /) -> None:
    if name.startswith("library."):
        asked: dict[str, Any] = {"shelf": (ONE,), name.split(".")[1]: value}
        shelf.save_shelf(SaveShelf(**asked), turned.append)
    else:
        settings.save_settings(SaveSettings(name, value), turned.append)


def next_start(folder: Path, /) -> State:
    run = settings.memory[:], shelf.memory[:]
    state = load((*FILES,), folder).state
    settings.memory[:], shelf.memory[:] = run
    return state


def test_each_failed_write_raises_and_a_file_is_unsaved_while_a_start_would_differ(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    draw = random.Random(2207)
    full: Sequence[str] = ()
    rewrite = disk.rewrite

    def written(path: Path, made: Callable[[], bytes], /) -> None:
        if path.relative_to(tmp_path).as_posix() in full:
            raise OSError(draw.choice((5, 13, 28)), "The write failed")
        rewrite(path, made)

    monkeypatch.setattr(disk, "rewrite", written)
    row: Json = {"id": "r1", "title": "One", "added": "2000", "file": "r1.webm"}
    held: Json = {"version": 1, "records": [row, "loose"], "imported": []}
    for _ in range(20):
        full = ()
        given: tuple[Json, ...] = (False, True, 0.0, 1.0, "1", None, [1])
        values: Json = {each: draw.choice(given) for each in (*CHANGES, "mix.gone")}
        disk.write(tmp_path / SETTINGS, {"version": 1, "values": values})
        disk.write(tmp_path / SHELF, held)
        alert, used = State(), load((*FILES,), tmp_path).state
        for _ in range(10):
            name, (kind, choices) = draw.choice([*CHANGES.items()])
            value = draw.choice(choices)
            full = draw.sample((SHELF, SETTINGS), draw.randint(0, 2))
            file = FILES[kind]
            before, turned = alert, list[Event]()
            failure = pytest.raises(OSError, match="The write failed")
            with failure if file in full else nullcontext():
                save(name, value, turned)
            used = used.put(replace(used[kind], **{name.split(".")[1]: value}))
            for event in turned:
                assert isinstance(event, SaveTurned)
                alert = save_turned(alert, event).state
            now = next_start(tmp_path)
            behind = {FILES[e] for e in FILES if repr(now[e]) != repr(used[e])}
            assert {*alert[LibraryState].unsaved} == behind
            assert file in full or file not in behind
            assert len(turned) == (alert != before)


def test_a_change_put_back_on_a_full_disk_leaves_nothing_unsaved_but_another_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*_: object) -> None:
        raise OSError(28, "No space left on device")

    disk.write(tmp_path / SETTINGS, {"version": 1, "values": {"mix.volume": False}})
    row: Json = {"id": "r1", "title": "One", "added": "2000"}
    last: Json = {"ref": "a", "label": "A", "starts": 2}
    held: Json = {"version": 1, "records": [row], "imported": [], "downloads": [last]}
    disk.write(tmp_path / SHELF, held)
    load((*FILES,), tmp_path)
    monkeypatch.setattr(disk, "rewrite", full)
    turned: list[Event] = []
    for name, value, told in (
        ("mix.volume", 0.0, (SETTINGS, True)),
        ("mix.auto_level", False, (SETTINGS, True)),
        ("mix.volume", MixState().volume, (SETTINGS, True)),
        ("mix.auto_level", True, (SETTINGS, False)),
        ("library.shelf", (), (SHELF, True)),
        ("library.shelf", (ONE,), (SHELF, False)),
        ("library.asked", (DownloadAsked("a", "A"),), (SHELF, True)),
        ("library.ended", ("a",), (SHELF, False)),
        ("library.shelf", (), (SHELF, True)),
        ("library.files", (AudioFile("r1", "r1.webm"),), (SHELF, True)),
    ):
        with pytest.raises(OSError, match="No space left"):
            save(name, value, turned)
        assert turned[-1] == SaveTurned(*told)
    assert len(turned) == 7


def test_what_another_program_adds_stays_and_only_a_choice_the_file_lacks_is_unsaved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    values: dict[str, Json] = {"voice.used": "robot", "mix.gone": 1}
    disk.write(tmp_path / SETTINGS, {"version": 1, "values": values, "later": [1]})
    load((*FILES,), tmp_path)
    added: dict[str, Json] = {"mix.auto_level": False, "mix.new": [2]}
    theirs: dict[str, Json] = {"voice.used": "deep", "mix.volume": 0.9, **added}
    both: dict[str, Json] = {"version": 1, "values": theirs, "later": 2, "theme": {}}
    disk.write(tmp_path / SETTINGS, both)
    turned: list[Event] = []

    def full(_descriptor: int) -> None:
        raise OSError(28, "No space left on device")

    save("mix.volume", 0.5, turned)
    monkeypatch.setattr(os, "fsync", full)
    for name, value in (
        ("mix.volume", 0.2),
        ("mix.volume", 0.5),
        ("mix.auto_level", True),
    ):
        with pytest.raises(OSError, match="No space left"):
            save(name, value, turned)

    assert disk.read(tmp_path / SETTINGS) == {
        "version": 1,
        "values": {**values, "mix.volume": 0.5, **added},
        "later": [1],
        "theme": {},
    }
    assert next_start(tmp_path)[MixState] == MixState(volume=0.5, auto_level=False)
    assert turned == [SaveTurned(SETTINGS, each) for each in (True, False, True)]


def test_a_setting_added_while_a_save_reaches_the_disk_or_waits_for_the_file_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / SETTINGS
    disk.write(file, {"version": 1, "values": {}})
    load((*FILES,), tmp_path)
    fsync, swap, read_text = os.fsync, os.replace, Path.read_text
    left, waits = ["fsync", "replace", "read"], list[float]()

    def adds(step: str, /) -> bool:
        if step not in left:
            return False
        left.remove(step)
        whole = json.loads(file.read_bytes())
        whole["values"][f"mix.{step}"] = 1
        file.write_text(json.dumps(whole), encoding="utf-8")
        return True

    def synced(descriptor: int) -> None:
        fsync(descriptor)
        adds("fsync")

    def held(source: str, target: Path) -> None:
        if adds("replace"):
            raise PermissionError(13, "held by another program")
        swap(source, target)

    def unread(path: Path, encoding: str) -> str:
        if adds("read"):
            raise PermissionError(13, "held by another program")
        return read_text(path, encoding)

    monkeypatch.setattr(os, "fsync", synced)
    monkeypatch.setattr(os, "replace", held)
    monkeypatch.setattr(Path, "read_text", unread)
    monkeypatch.setattr(disk.time, "sleep", waits.append)
    save("mix.volume", 0.5, [])

    names = {f"mix.{step}": 1 for step in ("fsync", "replace", "read")}
    whole = {"version": 1, "values": {**names, "mix.volume": 0.5}}
    assert (left, json.loads(file.read_bytes())) == ([], whole)
    assert waits == [0.01]


def test_a_file_that_changes_at_each_try_is_left_alone_and_the_next_save_takes_both(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file, fsync = tmp_path / SETTINGS, os.fsync
    load((*FILES,), tmp_path)
    file.parent.mkdir()
    turned, waits, turns = list[Event](), list[float](), count()

    def changed(descriptor: int) -> None:
        fsync(descriptor)
        whole = {"version": 1, "values": {"mix.new": next(turns)}}
        file.write_text(json.dumps(whole), encoding="utf-8")

    monkeypatch.setattr(os, "fsync", changed)
    monkeypatch.setattr(disk.time, "sleep", waits.append)
    with pytest.raises(PermissionError, match=r"settings\.json keeps changing"):
        save("mix.volume", 0.5, turned)
    monkeypatch.setattr(os, "fsync", fsync)
    alone = disk.read(file)
    save("mix.auto_level", False, turned)

    assert (alone, len(waits)) == ({"version": 1, "values": {"mix.new": 100}}, 99)
    both: Json = {"mix.new": 100, "mix.volume": 0.5, "mix.auto_level": False}
    assert disk.read(file) == {"version": 1, "values": both}
    assert turned == [SaveTurned(SETTINGS, True), SaveTurned(SETTINGS, False)]


def test_a_file_cut_gone_or_of_a_newer_version_while_the_app_is_open_is_written_over(
    tmp_path: Path,
) -> None:
    file = tmp_path / SETTINGS
    newer = b'{"version": 2, "values": {"mix.new": 1}}'
    for found in (b'{"version": 1, "val', None, newer):
        disk.write(file, {"version": 1, "values": {"mix.auto_level": False}})
        load((*FILES,), tmp_path)
        file.unlink()
        if found:
            file.write_bytes(found)

        save("mix.volume", 0.5, [])

        values: Json = {"mix.auto_level": False, "mix.volume": 0.5}
        assert disk.read(file) == {"version": 1, "values": values}, found
