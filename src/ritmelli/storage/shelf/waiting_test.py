import os
import random
import sys
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from ritmelli.features.library.state import Record
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import AudioFile, AudioReleased, DeleteAudio, SaveShelf
from ritmelli.storage.shelf import run

IDS = ("fixture0001", "fixture0002", "fixture0003")
ONE = IDS[0]
ENDS = ("close", "cut the power")
events: list[Event] = []


def _record(name: str, /) -> Record:
    return Record(name, "T", None, None, None, None, "2000")


def _reopened(folder: Path, /) -> None:
    run.opened(folder, State())


def _saved(folder: Path, *names: str) -> None:
    for name in names:
        (folder / "library" / f"{name}.webm").write_text(name, "utf-8")
    files = tuple(AudioFile(name, f"{name}.webm") for name in names)
    run.save_shelf(SaveShelf(tuple(map(_record, names)), files), events.append)


def _left_waiting(folder: Path, /) -> Path:
    audio = folder / "library" / f"{ONE}.webm"
    audio.parent.mkdir()
    _reopened(folder)
    _saved(folder, ONE)
    run.save_shelf(SaveShelf((), deleted=(ONE,)), events.append)
    return audio


def _shelf_file(folder: Path, /) -> dict[str, Json]:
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
    shelf_file = _shelf_file(tmp_path)
    waiting = shelf_file["waiting"]
    assert isinstance(waiting, list)
    loose = (here / "loose.webm").rename(tmp_path / "loose.webm").stat()
    seen: dict[str, Json] = {"size": loose.st_size, "modified": loose.st_mtime_ns}
    outside = [{"file": name, **seen} for name in ("../loose.webm", "\0")]
    damaged: list[Json] = ["newer.webm", {"file": "newer.webm"}, *outside]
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
    audio, shelf_file = _left_waiting(tmp_path), _shelf_file(tmp_path)
    stayed: list[bool] = []
    for name, data in (
        ("library.json", {}),
        ("shelf.json", {**shelf_file, "version": 2}),
        ("shelf.json", {**shelf_file, "waiting": {}}),
        ("shelf.json", shelf_file),
    ):
        disk.write(audio.with_name(name), data)
        _reopened(tmp_path)
        run.delete_waiting()
        stayed.append(audio.exists())
        audio.with_name("library.json").unlink(missing_ok=True)

    assert stayed == [True, True, True, False]
    assert _shelf_file(tmp_path) == {"version": 1, "records": [], "imported": []}


def test_on_a_full_disk_a_file_goes_only_when_the_disk_says_its_record_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*_: object) -> None:
        raise OSError(28, "no space left")

    audio, write = _left_waiting(tmp_path), disk.write
    monkeypatch.setattr(disk, "write", full)
    assert (len(run.delete_waiting()), audio.exists()) == (1, False)
    monkeypatch.setattr(disk, "write", write)
    _saved(tmp_path, ONE)
    monkeypatch.setattr(disk, "write", full)
    with pytest.raises(OSError):
        run.save_shelf(SaveShelf((), deleted=(ONE,)), events.append)
    with pytest.raises(OSError):
        run.delete_audio(DeleteAudio(ONE, in_use=False), events.append)
    assert (len(run.delete_waiting()), audio.exists()) == (1, True)
    monkeypatch.setattr(disk, "write", write)
    assert (run.delete_waiting(), audio.exists()) == ((), False)


@dataclass
class Used:
    """A folder in use. kept has what a person has to find there: the file of each
    record on the shelf, and each copy by hand."""

    here: Path
    held: set[str]
    shelf: dict[str, Record] = field(default_factory=dict[str, Record])
    kept: dict[str, bytes] = field(default_factory=dict[str, bytes])
    playing: str | None = None

    def there(self) -> dict[str, bytes]:
        return {path.stem: path.read_bytes() for path in self.here.glob("*.webm")}

    def act(self, action: str, name: str, content: bytes, /) -> None:
        path, on_shelf = self.here / f"{name}.webm", name in self.shelf
        if action in ("save", "copy by hand") and not on_shelf:
            if action != "save" or not path.exists():
                path.write_bytes(content)
            self.kept[name] = path.read_bytes()
            if action == "save":
                self.shelf[name] = _record(name)
                files = (AudioFile(name, path.name),)
                run.save_shelf(SaveShelf((*self.shelf.values(),), files), events.append)
                waiting = _shelf_file(self.here.parent).get("waiting")
                assert path.name not in str(waiting)
        elif action == "delete" and on_shelf:
            del self.shelf[name], self.kept[name]
            left = SaveShelf((*self.shelf.values(),), deleted=(name,))
            run.save_shelf(left, events.append)
            with suppress(PermissionError):
                run.delete_audio(DeleteAudio(name, name == self.playing), events.append)
        elif action == "play" and self.playing != name:
            released = AudioReleased(str(self.here / f"{self.playing}.webm"))
            self.playing = name if on_shelf else None
            with suppress(PermissionError):
                run.audio_released(released, events.append)
        elif action == "hold or let go":
            self.held.symmetric_difference_update({path.name})
        elif action in ENDS:
            self.playing = None
            if action == "close":
                notes = run.delete_waiting()
                assert len(notes) == len(self.there().keys() - self.kept.keys())
            _reopened(self.here.parent)


def test_any_order_of_actions_deletes_only_what_the_app_deleted_and_all_of_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held, real, draw = set[str](), Path.unlink, random.Random(7306)

    def unlink(path: Path, missing_ok: bool = False) -> None:
        if path.name in held:
            raise PermissionError(13, "held by another program")
        real(path, missing_ok)

    def unsynced(_: int, /) -> None:
        pass

    monkeypatch.setattr(Path, "unlink", unlink)
    monkeypatch.setattr(os, "fsync", unsynced)
    actions = (*("save", "delete", "play") * 2, "copy by hand", "hold or let go", *ENDS)
    for turn in range(100):
        app = Used(tmp_path / str(turn) / "library", held)
        app.here.mkdir(parents=True)
        _reopened(app.here.parent)
        for _ in range(14):
            content = draw.randbytes(draw.randint(1, 99))
            app.act(draw.choice(actions), draw.choice(IDS), content)
            assert app.kept.items() <= app.there().items()
        held.clear()
        app.act(draw.choice(ENDS), ONE, b"")
        assert app.there() == app.kept


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses this delete")
def test_a_file_windows_holds_open_goes_at_the_next_start(tmp_path: Path) -> None:
    audio = _left_waiting(tmp_path)
    with audio.open("rb"):
        told = run.delete_waiting()
    assert (len(told), audio.exists()) == (1, True)
    _reopened(tmp_path)
    assert not audio.exists()
