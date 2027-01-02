import json
import os
import random
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from dataclasses import replace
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
from ritmelli.storage.shelf.downloaded_again_test import refuse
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

    def written(path: Path, made: Callable[[], bytes], wait: float, /) -> None:
        if path.relative_to(tmp_path).as_posix() in full:
            raise OSError(draw.choice((5, 13, 28)), "The write failed")
        rewrite(path, made, wait)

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

    old: Json = {"vol": 0.0, "volume_auto": False}
    disk.write(tmp_path / "library/config.json", old)
    disk.write(tmp_path / SETTINGS, {"version": 1, "values": {"mix.volume": False}})
    row: Json = {"id": "r1", "title": "One", "added": "2000", "file": "one.webm"}
    last: Json = {"ref": "a", "label": "A", "starts": 2}
    held: Json = {"version": 1, "records": [row], "imported": [], "downloads": [last]}
    disk.write(tmp_path / SHELF, held)
    load((*FILES,), tmp_path)
    shelf.count_start((ONE,))
    monkeypatch.setattr(disk, "rewrite", full)
    monkeypatch.setattr(Path, "read_text", refuse)
    turned: list[Event] = []
    for name, value, told in (
        ("mix.volume", 0.0, (SETTINGS, True)),
        ("mix.auto_level", True, (SETTINGS, True)),
        ("mix.volume", MixState().volume, (SETTINGS, True)),
        ("mix.auto_level", False, (SETTINGS, False)),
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
    file = tmp_path / SETTINGS
    values: dict[str, Json] = {"voice.used": "robot", "mix.gone": 1}
    disk.write(file, {"version": 1, "values": values, "later": [1]})
    load((*FILES,), tmp_path)
    added: dict[str, Json] = {"mix.auto_level": False, "mix.new": [2]}
    theirs: dict[str, Json] = {"voice.used": "deep", "mix.volume": 0.9, **added}
    disk.write(file, {"version": 1, "values": theirs})
    alone: Json = {"version": 1, "values": {**values, "mix.volume": 0.5}, "later": [1]}
    turned: list[Event] = []

    def full(descriptor: int) -> None:
        if os.fstat(descriptor).st_size > len(disk.encoded(alone)):
            raise OSError(28, "No space left on device")

    def chosen(*choices: tuple[str, Json, bool]) -> None:
        for name, value, unsaved in choices:
            with pytest.raises(OSError, match="No space left"):
                save(name, value, turned)
            assert turned[-1] == SaveTurned(SETTINGS, unsaved), (name, value)

    save("mix.volume", 0.5, turned)
    both = {
        "version": 1,
        "values": {**values, "mix.volume": 0.5, **added},
        "later": [1],
    }
    assert (disk.read(file), turned) == (both, [])
    assert next_start(tmp_path)[MixState] == MixState(volume=0.5, auto_level=False)

    monkeypatch.setattr(os, "fsync", full)
    level = "mix.auto_level"
    chosen(("mix.volume", 0.2, True), ("mix.volume", 0.5, False), (level, False, False))
    chosen((level, True, True), (level, False, False))
    disk.write(file, alone)
    for read_text in (Path.read_text, refuse):
        monkeypatch.setattr(Path, "read_text", read_text)
        chosen((level, False, True), (level, True, False))
    assert len(turned) == 8


def test_a_setting_added_while_a_save_reaches_the_disk_or_waits_for_the_file_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / SETTINGS
    load((*FILES,), tmp_path)
    disk.write(file, {"version": 1, "values": {"mix.read": 1}})
    fsync, swap, read_text = os.fsync, os.replace, Path.read_text
    left = ["fsync", "replace"]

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
        if "fsync" in left:
            raise PermissionError(13, "held by another program")
        return read_text(path, encoding)

    monkeypatch.setattr(os, "fsync", synced)
    monkeypatch.setattr(os, "replace", held)
    monkeypatch.setattr(Path, "read_text", unread)
    save("mix.volume", 0.5, [])

    names = {f"mix.{step}": 1 for step in ("fsync", "replace", "read")}
    whole = {"version": 1, "values": {**names, "mix.volume": 0.5}}
    assert (left, json.loads(file.read_bytes())) == ([], whole)


def test_a_file_that_keeps_changing_is_left_alone_and_the_next_save_takes_both(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file, fsync = tmp_path / SETTINGS, os.fsync
    load((*FILES,), tmp_path)
    file.parent.mkdir()
    turned, writes = list[Event](), list[int]()

    def changed(descriptor: int) -> None:
        fsync(descriptor)
        writes.append(descriptor)
        if len(writes) < 6:
            whole = {"version": 1, "values": {"mix.new": len(writes)}}
            file.write_text(json.dumps(whole), encoding="utf-8")
        if len(writes) == 2:
            refuse()

    def each_write_takes_half_the_wait() -> float:
        return len(writes) * disk.TRIES * disk.STEP / 2

    monkeypatch.setattr(os, "fsync", changed)
    monkeypatch.setattr(disk.time, "perf_counter", each_write_takes_half_the_wait)
    with pytest.raises(TimeoutError, match=r"settings\.json keeps changing"):
        save("mix.volume", 0.5, turned)
    alone = disk.read(file)
    save("mix.auto_level", False, turned)

    assert alone == {"version": 1, "values": {"mix.new": 3}}
    both: Json = {"mix.new": 5, "mix.volume": 0.5, "mix.auto_level": False}
    assert disk.read(file) == {"version": 1, "values": both}
    assert turned == [SaveTurned(SETTINGS, True), SaveTurned(SETTINGS, False)]


def test_a_file_cut_unread_or_of_a_newer_version_while_the_app_is_open_is_written_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / SETTINGS
    disk.write(file, {"version": 1, "values": {"mix.auto_level": False}})
    load((*FILES,), tmp_path)
    unread = b'{"version": 1, "values": {"mix.new": 1}}'

    for found in (unread[:20], unread.replace(b"1", b"2", 1), unread):
        file.write_bytes(found)
        if found == unread:
            monkeypatch.setattr(Path, "open", refuse)
        save("mix.volume", 0.5, [])
        monkeypatch.undo()

        values: Json = {"mix.auto_level": False, "mix.volume": 0.5}
        assert disk.read(file) == {"version": 1, "values": values}, found
