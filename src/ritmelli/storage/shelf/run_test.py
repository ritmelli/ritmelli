from dataclasses import asdict, replace
from pathlib import Path

import pytest

from ritmelli.features.library.state import DownloadAsked, LibraryState, Record
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import AudioFile, SaveShelf
from ritmelli.storage.shelf import run

LEFT = '"downloads": [{"ref": "a", "label": "A", "starts": 0}]'


def test_the_old_shelf_opens_in_order_and_a_record_that_did_not_fit_comes_once_fixed(
    tmp_path: Path,
) -> None:
    old = tmp_path / "library" / "library.json"
    one: dict[str, Json] = {
        "id": "fixture0001",
        "title": "One",
        "added": "2000-01-01",
        "duration": 180.0,
        "last_pos": 83.4,
        "plays": 2,
        "file": "fixture0001.webm",
    }
    two: dict[str, Json] = {"id": "fixture0002", "title": "Two", "added": "2000-01-02"}
    three: dict[str, Json] = {"id": "fixture0003", "added": "2000-01-03"}
    events: list[Event] = []
    disk.write(old, [one, two, three])
    state, notes = run.opened(tmp_path, State())
    run.save_shelf(SaveShelf(state[LibraryState].shelf), events.append)
    disk.write(old, [one, two, {**three, "title": "Three"}])
    fixed = old.read_bytes()
    again, none = run.opened(tmp_path, State())

    first, second = state[LibraryState].shelf
    assert (first.duration, first.last_position, first.plays) == (180.0, 83.4, 2)
    assert second == Record("fixture0002", "Two", None, None, None, None, "2000-01-02")
    assert notes == (
        "library/library.json: record 3 (fixture0003) is kept in the file and not shown. The argument title is missing.",
    )
    ids = [record.id for record in again[LibraryState].shelf]
    assert ids == ["fixture0001", "fixture0002", "fixture0003"]
    assert (none, old.read_bytes(), events) == ((), fixed, [])


def test_a_record_saved_away_stays_away_and_a_repeated_id_takes_its_first_fit(
    tmp_path: Path,
) -> None:
    old = tmp_path / "library" / "library.json"
    away: dict[str, Json] = {"id": "fixture0001", "title": "Away", "added": "2000"}
    repeated: list[Json] = [
        {"id": "fixture0002", "title": title, "added": "2000"}
        for title in (2, "First that fits", "Second")
    ]
    disk.write(old, [away, *repeated])
    before = old.read_bytes()
    events: list[Event] = []
    state, notes = run.opened(tmp_path, State())
    gone, kept = state[LibraryState].shelf
    run.save_shelf(SaveShelf((kept,)), events.append)
    again, _ = run.opened(tmp_path, State())

    assert (gone.id, kept.title) == ("fixture0001", "First that fits")
    assert notes == (
        "library/library.json: record 2 (fixture0002) is kept in the file and not shown. The argument title cannot be 2.",
    )
    assert (again[LibraryState].shelf, old.read_bytes()) == ((kept,), before)


def test_a_new_old_id_comes_last_and_an_id_that_is_not_text_never_reaches_the_file(
    tmp_path: Path,
) -> None:
    old = tmp_path / "library" / "library.json"
    one: dict[str, Json] = {"id": "fixture0001", "title": "One", "added": "2000"}
    seven: dict[str, Json] = {"id": 7, "title": "Seven", "added": "2000"}
    three: dict[str, Json] = {"id": "fixture0003", "title": "Three", "added": "2000"}
    events: list[Event] = []
    disk.write(old, [one, seven])
    first, _ = run.opened(tmp_path, State())
    run.save_shelf(SaveShelf(first[LibraryState].shelf), events.append)
    disk.write(old, [three, one, seven])
    before = old.read_bytes()
    state, notes = run.opened(tmp_path, State())
    shelf = state[LibraryState].shelf
    run.save_shelf(SaveShelf(shelf), events.append)

    assert [record.id for record in shelf] == ["fixture0001", "fixture0003"]
    assert disk.read(tmp_path / "library" / "shelf.json") == {
        "version": 1,
        "records": [asdict(record) for record in shelf],
        "imported": ["fixture0001", "fixture0003"],
    }
    assert notes == (
        "library/library.json: record 3 (7) is kept in the file and not shown. The argument id cannot be 7.",
    )
    assert old.read_bytes() == before


def test_an_old_file_that_does_not_open_gives_a_note_and_the_shelf_file_loads(
    tmp_path: Path,
) -> None:
    here = tmp_path / "library"
    saved: dict[str, Json] = {"id": "fixture0001", "title": "Saved", "added": "2000"}
    disk.write(here / "shelf.json", {"version": 1, "records": [saved], "imported": []})
    (here / "library.json").write_bytes(b'[{"id": "fixture0002"')
    cut_state, cut = run.opened(tmp_path, State())
    cut_bytes = (here / "library.json").read_bytes()
    disk.write(here / "library.json", {})
    other_state, other = run.opened(tmp_path, State())

    record = Record("fixture0001", "Saved", None, None, None, None, "2000")
    assert cut_state[LibraryState].shelf == other_state[LibraryState].shelf == (record,)
    assert (cut, other) == (
        (
            "library/library.json does not open: Expecting ',' delimiter: line 1 column 22 (char 21). None of its records come in this run, and it is kept as it is",
        ),
        (
            "library/library.json does not open: it is not a list. None of its records come in this run, and it is kept as it is",
        ),
    )
    assert cut_bytes == b'[{"id": "fixture0002"'
    assert (here / "library.json").read_bytes() == b"{}"


def test_a_save_keeps_what_the_shelf_file_holds_and_gives_a_new_record_its_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "library" / "shelf.json"
    kept: dict[str, Json] = {
        "id": "fixture0001",
        "title": "Kept",
        "added": "2000",
        "file": "fixture0001.webm",
        "mood": [1, None],
    }
    untitled: dict[str, Json] = {"id": "fixture0002", "added": "2000"}
    records: list[Json] = [kept, "loose", untitled]
    theme: dict[str, Json] = {"dark": True}
    left: list[Json] = [{"ref": ref, "label": "L", "starts": 0} for ref in "abc"]
    shelf_file: dict[str, Json] = {
        "version": 1,
        "records": records,
        "imported": [],
        "theme": theme,
    }
    disk.write(target, {**shelf_file, "downloads": left})
    events: list[Event] = []
    state, notes = run.opened(tmp_path, State())
    [record] = state[LibraryState].shelf
    renamed = replace(record, title="Renamed")
    new = Record("fixture0009", "New", 60.0, "fixture0009", None, None, "2000")
    audio = AudioFile("fixture0009", "fixture0009.webm")

    def held(*_: object) -> None:
        raise PermissionError(13, "held by another program")

    monkeypatch.setattr(disk, "write", held)
    with pytest.raises(PermissionError):
        asked = (DownloadAsked("d", "D"),)
        run.save_shelf(
            SaveShelf((renamed, new), (audio,), asked, ("b",)), events.append
        )
    monkeypatch.undo()
    run.save_shelf(SaveShelf((renamed, new)), events.append)

    assert notes == (
        "library/shelf.json: record 2 (None) is kept in the file and not shown. It is not a JSON object.",
        "library/shelf.json: record 3 (fixture0002) is kept in the file and not shown. The argument title is missing.",
    )
    assert disk.read(target) == {
        **shelf_file,
        "records": [
            {**kept, **asdict(renamed)},
            {**asdict(new), "file": "fixture0009.webm"},
            "loose",
            untitled,
        ],
        "downloads": [
            {"ref": "a", "label": "L", "starts": 1},
            {"ref": "c", "label": "L", "starts": 1},
            {"ref": "d", "label": "D", "starts": 0},
        ],
    }


def test_a_shelf_file_that_does_not_open_is_never_saved_nor_anything_before_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = tmp_path / "library"
    disk.write(
        here / "library.json", [{"id": "fixture0001", "title": "Old", "added": "2000"}]
    )
    old = here.joinpath("library.json").read_bytes()
    events: list[Event] = []
    monkeypatch.setattr(run, "memory", [])
    with pytest.raises(RuntimeError, match=r"^storage is not opened: "):
        run.save_shelf(SaveShelf(()), events.append)
    reasons = {
        '{"version": 2, "records": [], "imported": []}': "its version 2 is newer than 1",
        '{"version": 1, "records": {}, "imported": []}': "its records is not a list",
        '{"version": 1, "records": []}': "it has no imported",
        '{"version": 1, "records": [], "imported": [["fixture0001"]]}': "its imported holds a list or an object",
        '{"version": 1, "records": [': "Expecting value: line 1 column 28 (char 27)",
        f'{{"version": 2, "records": [], "imported": [], {LEFT}}}': "its version 2 is newer than 1",
        f'{{"version": 1, "records": {{}}, "imported": [], {LEFT}}}': "its records is not a list",
    }
    for text in reasons:
        (here / "shelf.json").write_text(text, encoding="utf-8")
        state, notes = run.opened(tmp_path, State())
        with pytest.raises(RuntimeError) as refused:
            run.save_shelf(SaveShelf(state[LibraryState].shelf), events.append)
        blocked = f"library/shelf.json does not open: {reasons[text]}. It is kept as it is, and the shelf is not saved in this run"
        assert (notes, str(refused.value), run.left()) == ((blocked,), blocked, ())
        assert [record.id for record in state[LibraryState].shelf] == ["fixture0001"]
        assert (here / "shelf.json").read_text(encoding="utf-8") == text
        assert (here / "library.json").read_bytes() == old
