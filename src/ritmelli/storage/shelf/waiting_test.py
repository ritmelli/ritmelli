import os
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
SECOND = 1_000_000_000
events: list[Event] = []
swaps: list[float] = []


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
    write = disk.write

    def unlink(path: Path) -> None:
        if path.name in names:
            raise OSError(code, "held")
        os.unlink(path)

    def written(path: Path, data: Json, tries: float = disk.TRIES) -> None:
        swaps.append(tries)
        if path.name in names:
            raise OSError(code, "held")
        write(path, data, tries)

    monkeypatch.setattr(Path, "unlink", unlink)
    monkeypatch.setattr(disk, "write", written)


def waiting_of(folder: Path, /) -> list[str]:
    rows = shelf_file_of(folder).get("waiting")
    return [name for name in IDS if f"{name}.webm" in str(rows)]


def shelf_file_of(folder: Path, /) -> dict[str, Json]:
    data = disk.read(folder / "library" / "shelf.json")
    assert isinstance(data, dict)
    return data


def test_only_the_file_that_was_deleted_goes_and_each_other_one_stays(
    tmp_path: Path,
) -> None:
    here = tmp_path / "library"
    names = ("gone", "saved_again", "in_v070", "set_aside", "longer", "newer")
    saved(tmp_path, *names, "loose")
    (here / "loose.webm").rename(tmp_path / "loose.webm")
    run.save_shelf(SaveShelf((), waiting=(*names, "loose", "no file")), events.append)
    shelf_file = shelf_file_of(tmp_path)
    seen: dict[str, Json] = {"size": 5, "modified": SECOND}
    waiting: list[Json] = [
        {"file": f"{name}.webm", "size": len(name), "modified": SECOND}
        for name in names
    ]
    assert shelf_file["waiting"] == waiting
    unlike = [{"file": name, **seen} for name in ("../loose.webm", "\0")]
    twice: Json = {"file": "newer.webm", "size": 5, "modified": 1}
    damaged: list[Json] = ["newer.webm", {"file": "newer.webm"}, *unlike, twice, twice]
    again: Json = {"id": "s", "title": "S", "added": "2000", "file": "Saved_Again.webm"}
    records: Json = [again, {"id": 7, "file": "set_aside.webm"}, "row"]
    edited: Json = {"records": records, "waiting": [*damaged, *waiting]}
    disk.write(here / "shelf.json", shelf_file | edited)
    old: Json = [{"id": "x", "title": "X", "added": "2000", "file": "IN_V070.webm"}]
    disk.write(here / "library.json", old)
    (here / "longer.webm").write_text("another file", "utf-8")
    os.utime(here / "longer.webm", (1, 1))
    os.utime(here / "newer.webm", ns=(SECOND, SECOND + 100))
    before = {*tmp_path.rglob("*")}
    run.opened(tmp_path, State())

    assert before - {*tmp_path.rglob("*")} == {here / "gone.webm"}


def test_nothing_goes_while_a_shelf_file_does_not_open_and_the_file_still_waits(
    tmp_path: Path,
) -> None:
    audio = tmp_path / "library" / f"{ONE}.webm"
    saved(tmp_path, *IDS[:2])
    run.save_shelf(SaveShelf((record(IDS[1]),), waiting=(ONE,)), events.append)
    shelf_file = shelf_file_of(tmp_path)
    stayed: list[bool] = []
    for name, data in (
        ("library.json", {}),
        ("shelf.json", {**shelf_file, "version": 2}),
        ("shelf.json", {**shelf_file, "waiting": 5}),
        ("shelf.json", shelf_file),
    ):
        disk.write(audio.with_name(name), data)
        run.opened(tmp_path, State())
        stayed.append(audio.exists())
        audio.with_name("library.json").unlink(missing_ok=True)

    assert stayed == [True, True, True, False]
    disk.write(audio.with_name("library.json"), {})
    run.opened(tmp_path, State())
    run.save_shelf(SaveShelf((), waiting=(IDS[1],)), events.append)
    assert shelf_file_of(tmp_path) == {"version": 1, "records": [], "imported": []}


@pytest.mark.parametrize(("code", "goes"), [(ENOSPC, True), (EACCES, False)])
def test_a_file_goes_before_the_disk_says_its_record_left_only_to_make_room(
    code: int, goes: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved(tmp_path, *IDS)
    tried: list[float] = []
    write, audio = disk.write, tmp_path / "library" / f"{ONE}.webm"

    def refused(path: Path, data: Json, tries: float = disk.TRIES, /) -> None:
        tried.append(tries)
        if code == EACCES or audio.exists():
            raise OSError(code, "refused")
        write(path, data, tries)

    monkeypatch.setattr(disk, "write", refused)
    with pytest.raises(OSError):
        run.save_shelf(SaveShelf(()), events.append)
    for name in IDS:
        with suppress(PermissionError):
            run.delete_audio(DeleteAudio(name, in_use=False), events.append)
    closed = run.delete_waiting()
    state, notes = run.opened(tmp_path, State())

    left = () if goes else IDS
    assert tuple(each.id for each in state[LibraryState].shelf) == left
    assert {each.stem for each in audio.parent.glob("*.webm")} == {*left}
    said = "library/shelf.json is not saved. [Errno 13] refused"
    assert (closed, notes) == (() if goes else (said,), ())
    assert tried == ([100] * 3 if goes else [100, 100, 100, 100, 1])


def test_a_file_that_is_held_waits_and_the_others_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved(tmp_path, *IDS)
    for n, held in enumerate((f"{ONE}.webm", "shelf.json"), 1):
        hold(monkeypatch, held)
        with suppress(PermissionError):
            run.save_shelf(SaveShelf(tuple(map(record, IDS[n:]))), events.append)
        with pytest.raises(PermissionError):
            run.delete_audio(DeleteAudio(IDS[n - 1], in_use=False), events.append)
        assert waiting_of(tmp_path) == [ONE]
    hold(monkeypatch)
    run.save_shelf(SaveShelf((), waiting=IDS[2:]), events.append)
    assert waiting_of(tmp_path) == [*IDS]
    for left in (IDS[:2], IDS[:1], ()):
        hold(monkeypatch, *(f"{name}.webm" for name in left))
        _, notes = run.opened(tmp_path, State())
        there = {path.stem for path in (tmp_path / "library").glob("*.webm")}
        said = "waits for the next start. [Errno 13] held"
        assert (there, waiting_of(tmp_path)) == ({*left}, [*left])
        assert notes == tuple(f"library/{name}.webm {said}" for name in left)
    for code in (EACCES, ENOSPC):
        hold(monkeypatch)
        saved(tmp_path, ONE)
        run.save_shelf(SaveShelf((), waiting=(ONE,)), events.append)
        hold(monkeypatch, "shelf.json", code=code)
        _, notes = run.opened(tmp_path, State())
        assert not (tmp_path / "library" / f"{ONE}.webm").exists()
        assert notes == (f"library/shelf.json is not saved. [Errno {code}] held",)
        assert swaps[-1] == 1


def test_a_file_put_back_or_replaced_and_one_v070_lists_stay_after_a_power_cut(
    tmp_path: Path,
) -> None:
    here, names = tmp_path / "library", (*IDS, "replaced")
    cited = f"{IDS[2]}.webm"
    old: Json = [{"id": "x", "title": "X", "added": "2000", "file": cited}]
    disk.write(here / "library.json", old)
    saved(tmp_path, *names)
    for n, name in enumerate(names, 1):
        in_use = name != ONE
        shelf = SaveShelf(tuple(map(record, names[n:])), waiting=(name,) * in_use)
        run.save_shelf(shelf, events.append)
        run.delete_audio(DeleteAudio(name, in_use), events.append)
    (here / "replaced.webm").write_text("another file", "utf-8")
    for name in (IDS[1], "replaced"):
        run.audio_released(AudioReleased(str(here / f"{name}.webm")), events.append)
    assert {path.stem for path in here.glob("*.webm")} == {IDS[2], "replaced"}
    for name in IDS[:2]:
        (here / f"{name}.webm").write_text(name, "utf-8")
        os.utime(here / f"{name}.webm", (1, 1))
    (here / "library.json").unlink()
    run.opened(tmp_path, State())

    assert {path.stem for path in here.glob("*.webm")} == {*names}
