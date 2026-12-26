import os
import sys
from contextlib import suppress
from errno import EACCES, ENOSPC
from pathlib import Path

import pytest

from ritmelli.features.library.state import LibraryState, Record
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import AudioFile, DeleteAudio, SaveShelf
from ritmelli.storage.shelf import run

IDS = ("fixture0001", "fixture0002", "fixture0003")
ONE = IDS[0]
events: list[Event] = []


def record(name: str, /) -> Record:
    return Record(name, "T", None, None, None, None, "2000")


def _reopened(folder: Path, /) -> None:
    run.opened(folder, State())


def _saved(folder: Path, *names: str) -> None:
    for name in names:
        audio = folder / "library" / f"{name}.webm"
        audio.write_text(name, "utf-8")
        os.utime(audio, (1, 1))
    files = tuple(AudioFile(name, f"{name}.webm") for name in names)
    run.save_shelf(SaveShelf(tuple(map(record, names)), files), events.append)


def _left_waiting(folder: Path, /) -> Path:
    audio = folder / "library" / f"{ONE}.webm"
    audio.parent.mkdir()
    _reopened(folder)
    _saved(folder, ONE)
    run.save_shelf(SaveShelf((), deleted=(ONE,)), events.append)
    return audio


def shelf_file_of(folder: Path, /) -> dict[str, Json]:
    data = disk.read(folder / "library" / "shelf.json")
    assert isinstance(data, dict)
    return data


def test_only_the_file_that_was_deleted_goes_and_each_other_one_stays(
    tmp_path: Path,
) -> None:
    here = tmp_path / "library"
    names = ("gone", "saved_again", "in_v070", "set_aside", "longer", "newer")
    old: Json = [{"id": "x", "title": "X", "added": "2000", "file": "IN_V070.webm"}]
    disk.write(here / "library.json", old)
    _reopened(tmp_path)
    _saved(tmp_path, *names, "loose")
    run.save_shelf(SaveShelf((), deleted=(*names, "no file")), events.append)
    shelf_file = shelf_file_of(tmp_path)
    waiting = shelf_file["waiting"]
    assert isinstance(waiting, list)
    loose = (here / "loose.webm").rename(tmp_path / "loose.webm").stat()
    seen: dict[str, Json] = {"size": loose.st_size, "modified": loose.st_mtime_ns}
    names_seen = ("../loose.webm", "\0", "newer.webm", "newer.webm")
    unlike = [{"file": name, **seen} for name in names_seen]
    damaged: list[Json] = ["newer.webm", {"file": "newer.webm"}, *unlike]
    again: Json = {"id": "s", "title": "S", "added": "2000", "file": "Saved_Again.webm"}
    records: Json = [again, {"id": 7, "file": "set_aside.webm"}, "row"]
    edited: Json = {"records": records, "waiting": [*damaged, *waiting]}
    disk.write(here / "shelf.json", shelf_file | edited)
    at = (here / "longer.webm").stat().st_mtime_ns
    (here / "longer.webm").write_text("another file", "utf-8")
    os.utime(here / "longer.webm", ns=(at, at))
    os.utime(here / "newer.webm", ns=(at, at + 2_000_000_000))
    before = {*tmp_path.rglob("*")}
    _reopened(tmp_path)

    assert len(waiting) == len(names)
    assert before - {*tmp_path.rglob("*")} == {here / "gone.webm"}


def test_nothing_goes_while_a_shelf_file_does_not_open_and_the_file_still_waits(
    tmp_path: Path,
) -> None:
    audio, shelf_file = _left_waiting(tmp_path), shelf_file_of(tmp_path)
    stayed: list[bool] = []
    for name, data in (
        ("library.json", {}),
        ("shelf.json", {**shelf_file, "version": 2}),
        ("shelf.json", {**shelf_file, "waiting": {}}),
        ("shelf.json", shelf_file),
    ):
        disk.write(audio.with_name(name), data)
        _reopened(tmp_path)
        stayed.append(audio.exists())
        audio.with_name("library.json").unlink(missing_ok=True)

    assert stayed == [True, True, True, False]
    assert shelf_file_of(tmp_path) == {"version": 1, "records": [], "imported": []}


@pytest.mark.parametrize(("code", "goes"), [(ENOSPC, True), (EACCES, False)])
def test_a_file_goes_before_the_disk_says_its_record_left_only_to_make_room(
    code: int, goes: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "library").mkdir()
    _reopened(tmp_path)
    _saved(tmp_path, *IDS)
    tried: list[Path] = []
    write, audio = disk.write, tmp_path / "library" / f"{ONE}.webm"

    def refused(path: Path, data: Json, /) -> None:
        tried.append(path)
        if code == EACCES or audio.exists():
            raise OSError(code, "refused")
        write(path, data)

    monkeypatch.setattr(disk, "write", refused)
    with pytest.raises(OSError):
        run.save_shelf(SaveShelf((), deleted=IDS), events.append)
    for name in IDS[:2]:
        with suppress(PermissionError):
            run.delete_audio(DeleteAudio(name, in_use=False), events.append)
    assert (audio.exists(), len(tried)) == ((False, 4) if goes else (True, 3))
    state, notes = run.opened(tmp_path, State())

    left = () if goes else IDS
    assert tuple(each.id for each in state[LibraryState].shelf) == left
    assert {each.stem for each in audio.parent.glob("*.webm")} == {*left}
    assert (notes, len(tried)) == ((), 5 if goes else 3)


def test_a_file_that_is_held_waits_and_the_others_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "library").mkdir()
    _reopened(tmp_path)
    _saved(tmp_path, *IDS)
    run.save_shelf(SaveShelf((), deleted=IDS), events.append)

    def refused(*_: object) -> None:
        raise PermissionError(EACCES, "held")

    for held in (IDS[:2], IDS[:1], ()):

        def unlink(path: Path, held: tuple[str, ...] = held) -> None:
            if path.stem in held:
                raise PermissionError(EACCES, "held")
            os.unlink(path)

        monkeypatch.setattr(Path, "unlink", unlink)
        _, notes = run.opened(tmp_path, State())
        there = {path.stem for path in (tmp_path / "library").glob("*.webm")}
        said = "waits for the next start. [Errno 13] held"
        assert there == {*held}
        assert notes == tuple(f"library/{name}.webm {said}" for name in held)

    _saved(tmp_path, ONE)
    run.save_shelf(SaveShelf((), deleted=(ONE,)), events.append)
    monkeypatch.setattr(disk, "write", refused)
    _, notes = run.opened(tmp_path, State())
    assert not (tmp_path / "library" / f"{ONE}.webm").exists()
    assert notes == ("library/shelf.json is not saved. [Errno 13] held",)


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses this delete")
def test_a_file_windows_holds_open_goes_at_the_next_start(tmp_path: Path) -> None:
    audio = _left_waiting(tmp_path)
    with audio.open("rb"):
        _, notes = run.opened(tmp_path, State())
    assert (len(notes), audio.exists()) == (1, True)
    _reopened(tmp_path)
    assert not audio.exists()
