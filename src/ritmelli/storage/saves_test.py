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
    write_bytes = disk.write_bytes

    def written(path: Path, data: bytes, /, *before: Callable[[], object]) -> None:
        if path.relative_to(tmp_path).as_posix() in full:
            raise OSError(draw.choice((5, 13, 28)), "The write failed")
        write_bytes(path, data, *before)

    monkeypatch.setattr(disk, "write_bytes", written)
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
    monkeypatch.setattr(disk, "write_bytes", full)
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
