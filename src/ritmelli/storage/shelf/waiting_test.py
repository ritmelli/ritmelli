import os
import time
from contextlib import suppress
from errno import EACCES, ENOSPC
from pathlib import Path

import pytest

from ritmelli.features.library.state import LibraryState, Record
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import AudioFile, AudioReleased, DeleteAudio, SaveShelf
from ritmelli.storage.shelf import run

IDS = ("fixture0001", "fixture0002", "fixture0003")
ONE = IDS[0]
WINDOWS_TICK = 0.016
events: list[Event] = []
swaps: list[float] = []
listed: list[bool] = []


def record(name: str, /) -> Record:
    return Record(name, "T", None, None, None, None, "2000")


def saved(folder: Path, *names: str) -> None:
    (folder / "library").mkdir(exist_ok=True)
    run.opened(folder, State())
    for name in names:
        audio = folder / "library" / f"{name}.webm"
        audio.write_text(name, "utf-8")
        os.utime(audio, (1, 1))
    files = tuple(AudioFile(name, f"{name}.webm") for name in names)
    run.save_shelf(SaveShelf(tuple(map(record, names)), files), events.append)


def hold(monkeypatch: pytest.MonkeyPatch, *names: str, code: int = EACCES) -> None:
    monkeypatch.undo()
    listed.clear()
    write = disk.write

    def tried(path: Path, data: Json = None, tries: float = disk.TRIES) -> None:
        if data is not None:
            swaps.append(tries)
        if path.name in names:
            raise OSError(code, "held")
        if data is None and code != ENOSPC:
            assert path.name not in str(disk.read(path.with_name("shelf.json")))
        listed.append("waiting" in str(data))
        os.unlink(path) if data is None else write(path, data, tries)

    monkeypatch.setattr(Path, "unlink", tried)
    monkeypatch.setattr(disk, "write", tried)


def waiting_of(folder: Path, /) -> list[str]:
    return [n for n in IDS if f"{n}.webm" in str(shelf_file_of(folder).get("waiting"))]


def shelf_file_of(folder: Path, /) -> dict[str, Json]:
    data = disk.read(folder / "library" / "shelf.json")
    assert isinstance(data, dict)
    return data


def test_only_the_deleted_file_goes_and_the_others_stay(tmp_path: Path) -> None:
    here = tmp_path / "library"
    names = ("gone", "saved_again", "in_v070", "set_aside", "longer", "newer", "backup")
    saved(tmp_path, *names, "loose")
    (here / "loose.webm").rename(tmp_path / "loose.webm")
    run.save_shelf(SaveShelf((), waiting=(*names, "loose", "no file")), events.append)
    shelf_file = shelf_file_of(tmp_path)
    at = {name: (here / f"{name}.webm").stat().st_mtime_ns for name in names}
    rows: Json = [{"file": f"{n}.webm", "size": len(n), "modified": at[n]} for n in at]
    assert shelf_file["waiting"] == rows
    loose: Json = {"file": "../loose.webm", "size": 5, "modified": 1_000_000_000}
    twice: Json = {"file": "newer.webm", "size": 5, "modified": 1}
    damaged: list[Json] = ["newer.webm", {"file": "newer.webm"}, loose, twice, twice]
    again: Json = {"id": "s", "title": "S", "added": "2000", "file": "Saved_Again.webm"}
    records: Json = [again, {"id": 7, "file": "set_aside.webm"}, "row"]
    edited: Json = {"records": records, "waiting": [*damaged, *rows]}
    disk.write(here / "shelf.json", shelf_file | edited)
    old: Json = [{"id": "x", "title": "X", "added": "2000", "file": "IN_V070.webm"}]
    disk.write(here / "library.json", old)
    (here / "longer.webm").write_text("another file", "utf-8")
    os.utime(here / "longer.webm", ns=(0, at["longer"]))
    os.utime(here / "newer.webm", ns=(0, at["newer"] + 100))
    os.utime(here / "backup.webm", (1, 1))
    before = {*tmp_path.rglob("*")}
    run.opened(tmp_path, State())
    assert before - {*tmp_path.rglob("*")} == {here / "gone.webm"}


def test_a_file_waits_while_a_shelf_file_does_not_open(tmp_path: Path) -> None:
    audio = tmp_path / "library" / f"{ONE}.webm"
    saved(tmp_path, *IDS[:2])
    run.save_shelf(SaveShelf((record(IDS[1]),), waiting=(ONE,)), events.append)
    shelf_file = shelf_file_of(tmp_path)
    for name, data, stays in (
        ("library.json", {}, True),
        ("shelf.json", {**shelf_file, "waiting": 5}, True),
        ("shelf.json", shelf_file, False),
    ):
        disk.write(audio.with_name(name), data)
        run.opened(tmp_path, State())
        assert audio.exists() == stays
        audio.with_name("library.json").unlink(missing_ok=True)
    disk.write(audio.with_name("library.json"), {})
    run.opened(tmp_path, State())
    run.save_shelf(SaveShelf((), waiting=(IDS[1],)), events.append)
    assert shelf_file_of(tmp_path) == {"version": 1, "records": [], "imported": []}


@pytest.mark.parametrize(
    ("code", "long", "goes"),
    [(ENOSPC, 99, True), (ENOSPC, 1, False), (EACCES, 99, False)],
)
def test_a_file_goes_before_the_disk_says_its_record_left_only_to_make_room(
    code: int, long: int, goes: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved(tmp_path, *IDS)
    for name in IDS:
        (tmp_path / "library" / f"{name}.webm").write_text(name * long, "utf-8")
    tried: list[float] = []
    write, audio = disk.write, tmp_path / "library" / f"{ONE}.webm"

    def refused(path: Path, data: Json, tries: float = disk.TRIES, /) -> None:
        tried.append(tries)
        if code == EACCES or audio.exists():
            raise OSError(code, "refused")
        write(path, data, tries)

    monkeypatch.setattr(disk, "write", refused)
    with pytest.raises(OSError):
        run.save_shelf(SaveShelf((), waiting=(ONE,)), events.append)
    for name in IDS:
        with suppress(OSError):
            run.delete_audio(DeleteAudio(name, in_use=name == ONE), events.append)
    there = {each.stem for each in audio.parent.glob("*.webm")}
    assert there == ({ONE} if goes else {*IDS})
    closed = run.delete_waiting()
    state, notes = run.opened(tmp_path, State())
    left = () if goes else IDS
    assert tuple(each.id for each in state[LibraryState].shelf) == left
    assert {each.stem for each in audio.parent.glob("*.webm")} == {*left}
    said = f"library/shelf.json is not saved. [Errno {code}] refused"
    assert (closed, notes) == (() if goes else (said,), ())
    assert tried == [disk.TRIES] * (5 if goes else 3) + [1] + [disk.TRIES] * goes


def test_a_file_that_is_held_waits_and_the_others_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved(tmp_path, *IDS)
    for n, name in ((1, ONE), (2, ONE), (2, IDS[1])):
        hold(monkeypatch, "shelf.json" if n == 2 else f"{ONE}.webm")
        with suppress(PermissionError):
            run.save_shelf(SaveShelf(tuple(map(record, IDS[n:]))), events.append)
        with pytest.raises(PermissionError):
            run.delete_audio(DeleteAudio(name, in_use=False), events.append)
        assert waiting_of(tmp_path) == [ONE]
    audio, back = tmp_path / "library" / f"{ONE}.webm", SaveShelf((record(ONE),))
    at = audio.stat().st_mtime_ns
    assert at > 1_000_000_000 and str(at) in str(shelf_file_of(tmp_path))
    hold(monkeypatch)
    run.save_shelf(SaveShelf((), waiting=IDS[2:]), events.append)
    for left in (IDS[:2], IDS[:1], ()):
        hold(monkeypatch, *(f"{name}.webm" for name in left))
        _, notes = run.opened(tmp_path, State())
        there = {path.stem for path in (tmp_path / "library").glob("*.webm")}
        said = "waits for the next start. [Errno 13] held"
        assert (there, waiting_of(tmp_path)) == ({*left}, [*left])
        assert notes == tuple(f"library/{name}.webm {said}" for name in left)
        assert listed == [False, False, *[True] * bool(left)]
    for code in (EACCES, ENOSPC):
        saved(tmp_path, ONE)
        run.save_shelf(SaveShelf((), waiting=(ONE,)), events.append)
        hold(monkeypatch, "shelf.json", code=code)
        _, notes = run.opened(tmp_path, State())
        assert audio.exists()
        assert notes == (f"library/shelf.json is not saved. [Errno {code}] held",)
        assert swaps[-1] == 1
        hold(monkeypatch)
    saved(tmp_path, ONE)
    run.save_shelf(SaveShelf((), waiting=(ONE,)), events.append)
    os.unlink(audio)
    run.save_shelf(back, events.append)
    audio.write_text(ONE, "utf-8")
    run.save_shelf(SaveShelf((), waiting=(ONE,)), events.append)
    hold(monkeypatch, "shelf.json")
    time.sleep(WINDOWS_TICK)
    with pytest.raises(PermissionError):
        run.save_shelf(back, events.append)
    hold(monkeypatch)
    run.opened(tmp_path, State())
    assert audio.exists()


def test_a_file_replaced_and_one_v070_lists_stay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here, names = tmp_path / "library", (*IDS, "replaced")
    old: Json = [{"id": "x", "title": "X", "added": "2000", "file": "fixture0003.webm"}]
    disk.write(here / "library.json", old)
    saved(tmp_path, *names)
    hold(monkeypatch)
    for n, name in enumerate(names, 1):
        in_use = name != ONE
        shelf = SaveShelf(tuple(map(record, names[n:])), waiting=(name,) * in_use)
        run.save_shelf(shelf, events.append)
        run.delete_audio(DeleteAudio(name, in_use), events.append)
    assert listed == [False, False, True, True, True]
    (here / "replaced.webm").write_text("another file", "utf-8")
    for name in (IDS[1], "replaced"):
        run.audio_released(AudioReleased(str(here / f"{name}.webm")), events.append)
    assert "waiting" not in shelf_file_of(tmp_path)
    (here / "library.json").unlink()
    run.opened(tmp_path, State())
    assert {path.stem for path in here.glob("*.webm")} == {IDS[2], "replaced"}
