from pathlib import Path

import pytest

from ritmelli.features.library.state import Record
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import (
    AudioFile,
    AudioFound,
    DeleteAudio,
    FindAudio,
    SaveShelf,
)
from ritmelli.storage.shelf import run

SONG = Record("fixture0001", "Song", None, None, None, None, "2000")
ROW: dict[str, Json] = {"id": "fixture0001", "title": "Song", "added": "2000"}


def refuse(*_: object, **__: object) -> None:
    raise PermissionError(13, "held by another program")


def download(folder: Path, name: str, *others: Record) -> None:
    (folder / "library").mkdir(exist_ok=True)
    (folder / "library" / name).write_text(name)
    saved = SaveShelf((SONG, *others), (AudioFile(SONG.id, name),))
    run.save_shelf(saved, list[Event]().append)


def plays() -> str:
    events: list[Event] = []
    run.find_audio(FindAudio(SONG.id), events.append)
    [said] = events
    return Path(said.stream).read_text("utf-8") if isinstance(said, AudioFound) else ""


def files(folder: Path) -> set[str]:
    return {e.name for e in (folder / "library").iterdir() if e.suffix != ".json"}


def test_a_song_on_the_shelf_keeps_its_file_and_the_new_one_goes(
    tmp_path: Path,
) -> None:
    run.opened(tmp_path, State())
    for name in ("a.webm", "a.m4a", "a.webm"):
        download(tmp_path, name)

    assert (plays(), files(tmp_path)) == ("a.webm", {"a.webm"})

    download(tmp_path, "b.webm")
    run.save_shelf(SaveShelf(()), list[Event]().append)
    run.delete_audio(DeleteAudio(SONG.id, in_use=False), list[Event]().append)

    assert files(tmp_path) == set()


def test_a_song_whose_file_is_gone_or_has_no_good_name_takes_the_new_one(
    tmp_path: Path,
) -> None:
    shelf = tmp_path / "library" / "shelf.json"
    for file in (None, "gone.webm", r"..\x.webm"):
        records: list[Json] = [ROW | {"file": file}]
        disk.write(shelf, {"version": 1, "records": records, "imported": []})
        (shelf.parent / r"..\x.webm").write_text("x")
        run.opened(tmp_path, State())
        download(tmp_path, "new.webm")
        run.opened(tmp_path, State())

        assert plays() == "new.webm"


def test_analysis_from_a_stream_does_not_hold_a_later_download(tmp_path: Path) -> None:
    emit = list[Event]().append
    run.opened(tmp_path, State())
    run.save_shelf(SaveShelf((SONG,)), emit)
    run.find_audio(FindAudio(SONG.id, lane="library.analyze"), emit)
    run.save_shelf(SaveShelf(()), emit)
    download(tmp_path, "new.webm")
    run.save_shelf(SaveShelf(()), emit)
    run.delete_audio(DeleteAudio(SONG.id, in_use=False, analyzing=True), emit)

    assert files(tmp_path) == set()


def test_a_copy_goes_only_once_the_shelf_is_saved_and_stays_when_the_disk_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run.opened(tmp_path, State())
    download(tmp_path, "a.webm")
    monkeypatch.setattr(disk, "write", refuse)
    with pytest.raises(PermissionError):
        download(tmp_path, "not_saved.webm")
    monkeypatch.undo()
    monkeypatch.setattr(Path, "unlink", refuse)
    download(tmp_path, "held.webm")
    monkeypatch.undo()
    download(tmp_path, "b.webm")

    kept = {"a.webm", "not_saved.webm", "held.webm"}
    assert (plays(), files(tmp_path)) == ("a.webm", kept)


def test_a_copy_stays_when_its_name_is_the_one_of_another_file(tmp_path: Path) -> None:
    here = tmp_path / "library"
    other = Record("fixture0002", "Other", None, None, None, None, "2000")
    rows: list[Json] = [
        {"id": "fixture0002", "title": "Other", "added": "2000", "file": "other.webm"},
        {"id": "fixture0003", "title": "Left", "added": "2000", "file": "left.webm"},
        {"id": "fixture0004", "file": "hidden.webm"},
        "loose",
    ]
    disk.write(here / "library.json", [ROW | {"id": "old", "file": "old.webm"}])
    disk.write(here / "shelf.json", {"version": 1, "records": rows, "imported": []})
    run.opened(tmp_path, State())
    download(tmp_path, "a.webm", other)
    waits = DeleteAudio("fixture0003", in_use=True)
    run.delete_audio(waits, list[Event]().append)
    kept = ("other.webm", "OLD.webm", "HIDDEN.webm", "LEFT.webm")
    for name in (*kept, "free.webm"):
        download(tmp_path, name, other)

    assert (plays(), files(tmp_path)) == ("a.webm", {"a.webm", *kept})


def test_no_copy_goes_while_the_old_file_does_not_open(tmp_path: Path) -> None:
    here = tmp_path / "library"
    gone: Json = ROW | {"file": "gone.webm"}
    disk.write(here / "shelf.json", {"version": 1, "records": [gone], "imported": []})
    (here / "library.json").write_bytes(b'[{"id": "fixture0002"')
    run.opened(tmp_path, State())
    download(tmp_path, "a.webm")
    download(tmp_path, "b.webm")

    assert (plays(), files(tmp_path)) == ("a.webm", {"a.webm", "b.webm"})
