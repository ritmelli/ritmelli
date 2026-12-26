from pathlib import Path

import pytest

from ritmelli.features.library.state import Record
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import (
    AudioFile,
    AudioFound,
    AudioMissing,
    DeleteAudio,
    FindAudio,
    SaveShelf,
)
from ritmelli.storage.shelf import run

NEW = Record("fixture0001", "New", None, None, None, None, "2000")
BARE = AudioFile("fixture0001", "fixture0001.webm")


def test_a_record_finds_its_file_in_the_library_folder_only_while_on_the_shelf(
    tmp_path: Path,
) -> None:
    here = tmp_path / "library"
    one: Json = {"id": "fixture0001", "title": "One", "added": "2000", "file": "a.webm"}
    disk.write(here / "library.json", [one])
    (here / "a.webm").write_text("a.webm")
    find = FindAudio("fixture0001")
    events: list[Event] = []
    run.opened(tmp_path, State())
    run.find_audio(find, events.append)
    run.save_shelf(SaveShelf(()), events.append)
    run.find_audio(find, events.append)

    assert events == [AudioFound(find, str(here / "a.webm")), AudioMissing(find)]


def test_a_file_that_is_missing_or_not_a_bare_name_is_never_found_nor_deleted(
    tmp_path: Path,
) -> None:
    here = tmp_path / "library"
    planted = [r"..\x.webm", "x.webm:s"]
    rows: list[Json] = [
        {"id": f"fixture000{n}", "title": "T", "added": "2000", "file": name}
        for n, name in enumerate([*planted, "..", "missing.webm"], 1)
    ]
    disk.write(here / "shelf.json", {"version": 1, "records": rows, "imported": []})
    for name in planted:
        (here / name).write_text(name)
    finds = [FindAudio(f"fixture000{n}") for n in range(1, 5)]
    events: list[Event] = []
    run.opened(tmp_path, State())
    for find in finds:
        run.find_audio(find, events.append)
    run.save_shelf(
        SaveShelf((), deleted=tuple(find.record for find in finds)), events.append
    )
    for find in finds:
        run.delete_audio(DeleteAudio(find.record, in_use=False), events.append)

    assert events == [AudioMissing(find) for find in finds]


def test_a_new_record_takes_only_a_bare_file_name_and_its_file_goes_once_it_left(
    tmp_path: Path,
) -> None:
    here = tmp_path / "library"
    disk.write(here / "shelf.json", {"version": 1, "records": [], "imported": []})
    before = (here / "shelf.json").read_bytes()
    events: list[Event] = []
    run.opened(tmp_path, State())
    folder = AudioFile("fixture0001", r"sub\fixture0001.webm")
    with pytest.raises(ValueError) as refused:
        run.save_shelf(SaveShelf((NEW,), (folder,)), events.append)
    after_refused = (here / "shelf.json").read_bytes()
    run.save_shelf(SaveShelf((NEW,), (BARE,)), events.append)
    (here / "fixture0001.webm").write_text("fixture0001.webm")
    run.save_shelf(SaveShelf((), deleted=("fixture0001",)), events.append)
    for _ in range(2):
        run.delete_audio(DeleteAudio("fixture0001", in_use=False), events.append)
    gone = not (here / "fixture0001.webm").exists()
    (here / "fixture0001.webm").write_text("copied by hand")
    run.delete_audio(DeleteAudio("fixture0001", in_use=False), events.append)

    assert str(refused.value) == (
        rf"AudioFile(fixture0001): sub\fixture0001.webm is not a bare file name in {here}."
    )
    assert after_refused == before
    assert (gone, (here / "fixture0001.webm").exists()) == (True, True)


def test_the_file_of_an_imported_record_stays_while_the_old_file_lists_it_in_any_case(
    tmp_path: Path,
) -> None:
    here = tmp_path / "library"
    one: dict[str, Json] = {"id": "fixture0001", "added": "2000"}
    disk.write(here / "library.json", [one | {"file": "X.webm"}])
    records: list[Json] = [one | {"title": "One", "file": "x.WEBM"}]
    shelf_file: Json = {"version": 1, "records": records, "imported": ["fixture0001"]}
    disk.write(here / "shelf.json", shelf_file)
    (here / "x.WEBM").write_text("x.WEBM")
    events: list[Event] = []
    run.opened(tmp_path, State())
    run.save_shelf(SaveShelf((), deleted=("fixture0001",)), events.append)
    run.delete_audio(DeleteAudio("fixture0001", in_use=False), events.append)

    assert (here / "x.WEBM").read_text("utf-8") == "x.WEBM"


def test_the_file_of_a_record_back_on_the_shelf_stays(tmp_path: Path) -> None:
    audio = tmp_path / "library" / "fixture0001.webm"
    events: list[Event] = []
    run.opened(tmp_path, State())
    run.save_shelf(SaveShelf((NEW,), (BARE,)), events.append)
    audio.write_text("fixture0001.webm")
    run.save_shelf(SaveShelf((), deleted=("fixture0001",)), events.append)
    run.save_shelf(SaveShelf((NEW,)), events.append)
    run.delete_audio(DeleteAudio("fixture0001", in_use=False), events.append)

    assert audio.read_text("utf-8") == "fixture0001.webm"
    run.save_shelf(SaveShelf((), deleted=("fixture0001",)), events.append)
    run.delete_audio(DeleteAudio("fixture0001", in_use=False), events.append)
    assert not audio.exists()
    run.save_shelf(SaveShelf(()), events.append)
    assert "waiting" not in audio.with_name("shelf.json").read_text("utf-8")


def test_nothing_is_deleted_when_the_old_file_or_the_shelf_file_did_not_open(
    tmp_path: Path,
) -> None:
    here = tmp_path / "library"
    saved: Json = {"id": "fixture0001", "title": "S", "added": "2000", "file": "a.webm"}
    here.mkdir()
    (here / "a.webm").write_text("a.webm")
    events: list[Event] = []
    (here / "library.json").write_bytes(b'[{"id": "fixture0002"')
    disk.write(here / "shelf.json", {"version": 1, "records": [saved], "imported": []})
    run.opened(tmp_path, State())
    run.save_shelf(SaveShelf(()), events.append)
    with pytest.raises(RuntimeError) as cut:
        run.delete_audio(DeleteAudio("fixture0001", in_use=False), events.append)
    (here / "library.json").write_bytes(b"[]")
    disk.write(here / "shelf.json", {"version": 2, "records": [saved], "imported": []})
    run.opened(tmp_path, State())
    with pytest.raises(RuntimeError) as newer:
        run.delete_audio(DeleteAudio("fixture0001", in_use=False), events.append)

    assert [str(cut.value), str(newer.value)] == [
        "no audio file is deleted in this run: library/library.json does not open: Expecting ',' delimiter: line 1 column 22 (char 21). None of its records come in this run, and it is kept as it is",
        "no audio file is deleted in this run: library/shelf.json does not open: its version 2 is newer than 1. It is kept as it is, and the shelf is not saved in this run",
    ]
    assert (here / "a.webm").read_text("utf-8") == "a.webm"
