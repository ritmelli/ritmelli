import os
import tomllib
from functools import partial
from itertools import count
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from ritmelli.features.library.state import LibraryState
from ritmelli.features.mix.state import MixState
from ritmelli.kernel import Event
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveTurned
from ritmelli.storage.saves_kept_test import CUT, OTHER, chosen, copies, refuse_three
from ritmelli.storage.saves_test import FILES, SETTINGS, SHELF, save
from ritmelli.storage.saves_tries_test import file as file
from ritmelli.storage.settings.run import FILE
from ritmelli.storage.shelf.downloaded_again_test import refuse
from ritmelli.storage.start import load

NEWER = b'{"version": 2, "values": {"mix.volume": 0.3}}'
NEVER = MixState().volume
TOLD = [SaveTurned(SETTINGS, True), SaveTurned(SETTINGS, False)]
THEIRS: dict[str, Json] = {"mix.volume": 0.4, "voice.used": "robot"}
WHOLE = disk.encoded({"version": 1, "values": THEIRS, "later": [1]})
JOINED = {"version": 1, "values": {**THEIRS, "mix.volume": 0.3}, "later": [1]}
PIECE = Path(__file__).parents[3] / "ui/src/pieces/shelf"


def opened(file: Path, /) -> tuple[tuple[str, ...], float]:
    state = load((*FILES,), file.parents[1]).state
    return state[LibraryState].unread, state[MixState].volume


def hold(patch: pytest.MonkeyPatch, *names: str) -> list[str]:
    """Refuses one reading of a file for each time that its name is in the list."""
    read_bytes, left = Path.read_bytes, [*names]

    def read(path: Path) -> bytes:
        if path.name in left:
            left.remove(path.name)
            refuse()
        return read_bytes(path)

    patch.setattr(Path, "read_bytes", read)
    return left


def test_a_file_that_does_not_open_is_marked_and_kept_once_and_the_choices_are_saved(
    file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file.with_name("shelf.json").write_bytes(CUT)
    kept, marked = {"shelf.json": CUT}, ((SETTINGS, SHELF), NEVER)
    for n, found in ((1, CUT), (2, b""), (3, NEWER), (1, CUT)):
        file.write_bytes(found)
        assert [opened(file), opened(file)] == [marked, marked]
        assert (file.read_bytes(), copies(file)) == (found, kept)
        kept[f"{n}.json"] = found
        assert chosen(0.3, file)
        assert chosen(0.2, file)
        assert copies(file) == kept
        assert opened(file) == ((SHELF,), 0.2)

    file.write_bytes(b"")
    opened(file)
    with monkeypatch.context() as patched:
        patched.setattr(disk.time, "perf_counter", count().__next__)
        with pytest.raises(PermissionError, match=f"ended as {FILE} got its copy"):
            save("mix.volume", 0.3, [])
    file.with_name("settings.unopened-1.json").unlink()
    assert chosen(0.3, file)
    assert copies(file) == {"shelf.json": CUT, "2.json": b"", "3.json": NEWER}


def test_a_file_held_as_the_app_opens_is_waited_for_once_and_then_keeps_its_settings(
    file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file.write_bytes(WHOLE)
    waits, turned, tries = list[float](), list[Event](), int(disk.TRIES)
    monkeypatch.setattr(disk.time, "sleep", waits.append)

    def held_from_now(_: int) -> None:
        held.extend([file.name] * tries)

    with monkeypatch.context() as patched:
        broken = Mock(side_effect=OSError(5, "I/O error"))
        patched.setattr(Path, "read_bytes", broken)
        assert (opened(file)[0][0], waits) == (SETTINGS, [])
    held = hold(monkeypatch, *[file.name] * (tries - 1))
    assert opened(file) == ((), 0.4)
    held[:] = [file.name] * (tries + 1)
    assert opened(file) == ((SETTINGS,), NEVER)
    with pytest.raises(PermissionError, match="held by another program"):
        save("mix.volume", NEVER, turned)
    assert (held, waits) == ([], [disk.STEP] * (tries - 1) * 2)
    with monkeypatch.context() as patched:
        patched.setattr(os, "fsync", held_from_now)
        with pytest.raises(PermissionError, match="held by another program"):
            save("mix.volume", 0.3, turned)
    held.clear()
    assert (file.read_bytes(), copies(file)) == (WHOLE, {})
    save("mix.volume", 0.3, turned)

    assert turned == TOLD
    assert disk.read(file) == JOINED
    assert copies(file) == {"1.json": WHOLE}


def test_with_no_links_the_copy_goes_first_and_no_failure_or_change_loses_the_file(
    file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fsync, turned = os.fsync, list[Event]()

    def name_taken(_: Path, beside: Path) -> None:
        beside.write_bytes(b"[")
        raise OSError(22, "The disk has no links")

    def no_room(for_the_copy: bool, descriptor: int) -> None:
        if (os.fstat(descriptor).st_size == len(CUT)) == for_the_copy:
            raise OSError(28, "No space left on device")

    def repaired(descriptor: int) -> None:
        fsync(descriptor)
        if os.fstat(descriptor).st_size == len(CUT):
            file.write_bytes(WHOLE)
            held.append(file.name)

    file.write_bytes(CUT)
    monkeypatch.setattr(os, "link", name_taken)
    for level, for_the_copy in ((0.4, False), (0.3, False), (0.3, True)):
        monkeypatch.setattr(os, "fsync", partial(no_room, for_the_copy))
        with pytest.raises(OSError, match="No space left"):
            save("mix.volume", level, turned)
        if level == 0.4:
            opened(file)
    assert (file.read_bytes(), copies(file)) == (CUT, {"1.json": b"["})
    monkeypatch.setattr(os, "fsync", repaired)
    with monkeypatch.context() as patched:
        held = hold(patched, *(f"settings.unopened-{n}.json" for n in (1, 2, 3)))
        save("voice.used", "robot", turned)

    assert turned == [TOLD[0], *TOLD]
    assert disk.read(file) == JOINED
    assert copies(file) == {"1.json": b"[", "2.json": CUT, "3.json": WHOLE}


def test_a_copy_that_the_system_tells_nothing_of_stays_and_the_next_name_is_taken(
    file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(real: Any, name: str, error: OSError, path: Any, **given: Any) -> Any:
        if Path(str(path)).name.startswith(name):
            raise error
        return real(path, **given)

    waits, kept = list[float](), {"1.json": b"["}
    monkeypatch.setattr(disk.time, "sleep", waits.append)
    file.with_name("settings.unopened-1.json").write_bytes(b"[")
    denied, broken = PermissionError(13, "Denied"), OSError(5, "I/O error")
    for call, name, error in (
        ("stat", "settings.unopened-1.json", denied),
        ("stat", "settings.unopened-1.json", broken),
        ("stat", "settings.unopened-", denied),
        ("scandir", "library", broken),
    ):
        for found in (OTHER * len(kept), CUT * len(kept)):
            kept[f"{len(kept) + 1}.json"] = found
            file.write_bytes(found)
            with monkeypatch.context() as patched:
                look = partial(refused, getattr(os, call), name, error)
                patched.setattr(os, call, look)
                if found.endswith(CUT):
                    assert opened(file) == ((SETTINGS,), NEVER)
                refuse_three(patched, of_itself=False)
                assert chosen(0.3, file)
            assert copies(file) == kept, (call, name)

    assert len(waits) == 3 * 2 * 4 + 1


def test_the_page_names_the_file_and_its_copies_as_the_storage_does() -> None:
    piece = (PIECE / "piece.js").read_text("utf-8")
    texts = tomllib.loads((PIECE / "texts.toml").read_text("utf-8"))

    assert f'SETTINGS_FILE = "{FILE}"' in piece
    assert '[SETTINGS_FILE]: "shelf.settings_unread"' in piece
    for said in texts["shelf.settings_unread"].values():
        assert "{file}" in said and "settings.unopened." in said
