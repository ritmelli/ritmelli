import os
import random
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from ritmelli.features.library.state import LibraryState, Record
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import AudioFile, AudioReleased, DeleteAudio, SaveShelf
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.waiting_test import IDS, ONE, record

ENDS = ("close", "cut the power")
SHELF = "shelf.json"
events: list[Event] = []


@dataclass
class Used:
    """A folder in use, with the names something holds. kept has what a person has to
    find there: the file of each record that was not deleted, also of one the disk lost
    or brought back, and each copy by hand. unsaid has the deletes that did not reach
    the disk before the app ended: nobody knows of them, so their files may stay."""

    here: Path
    held: set[str]
    shelf: dict[str, Record] = field(default_factory=dict[str, Record])
    kept: dict[str, bytes] = field(default_factory=dict[str, bytes])
    deleted: dict[str, bytes] = field(default_factory=dict[str, bytes])
    times: dict[str, int] = field(default_factory=dict[str, int])
    unsaid: set[str] = field(default_factory=set[str])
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
                self.shelf[name] = record(name)
                self.save((AudioFile(name, path.name),))
        elif action == "delete" and on_shelf:
            del self.shelf[name]
            self.deleted[name] = self.kept.pop(name)
            self.times[name] = path.stat().st_mtime_ns
            in_use = name == self.playing
            self.save(waiting=(name,) * in_use)
            run.delete_audio(DeleteAudio(name, in_use), events.append)
        elif action == "put back" and name in self.deleted and not on_shelf:
            if not path.exists() and run.memory[0].saved == run.memory[0].shelf:
                self.kept[name] = self.deleted[name]
                path.write_bytes(self.kept[name])
                os.utime(path, ns=(0, self.times[name]))
        elif action == "play" and self.playing != name:
            released = AudioReleased(str(self.here / f"{self.playing}.webm"))
            self.playing = name if on_shelf else None
            run.audio_released(released, events.append)
        elif action == "close":
            notes = run.delete_waiting()
            left = self.there().keys() - self.kept.keys() - self.unsaid
            told = {name for name in IDS if f"{name}.webm waits" in str(notes)}
            assert left <= told or SHELF in self.held

    def save(
        self, files: tuple[AudioFile, ...] = (), waiting: tuple[str, ...] = ()
    ) -> None:
        saved = SaveShelf((*self.shelf.values(),), files, waiting)
        with suppress(PermissionError):
            run.save_shelf(saved, events.append)

    def open(self) -> None:
        now = run.memory[0]
        if now.saved != now.shelf:
            self.unsaid |= self.deleted.keys()
        state, _ = run.opened(self.here.parent, State())
        self.playing = None
        self.shelf = {each.id: each for each in state[LibraryState].shelf}
        for name in self.shelf:
            self.kept.setdefault(name, self.deleted.get(name, b""))


def test_any_order_of_actions_deletes_only_what_the_app_deleted_and_all_of_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held, draw, ended = set[str](), random.Random(7306), 0
    real, write = Path.unlink, disk.write

    def unlink(path: Path, missing_ok: bool = False) -> None:
        if path.name in held:
            raise PermissionError(13, "held by another program")
        real(path, missing_ok)

    def written(path: Path, data: Json, tries: float = disk.TRIES, /) -> None:
        if path.name in held:
            raise PermissionError(13, "held by another program")
        write(path, data, tries)

    def unsynced(_: int, /) -> None:
        pass

    monkeypatch.setattr(Path, "unlink", unlink)
    monkeypatch.setattr(disk, "write", written)
    monkeypatch.setattr(os, "fsync", unsynced)
    actions = (
        *("save", "delete", "play") * 2,
        "copy by hand",
        "put back",
        "hold",
        *ENDS,
    )
    for turn in range(200):
        app = Used(tmp_path / str(turn) / "library", held)
        app.here.mkdir(parents=True)
        run.opened(app.here.parent, State())
        for _ in range(14):
            action, name = draw.choice(actions), draw.choice(IDS)
            if action == "hold":
                held ^= {draw.choice((SHELF, f"{name}.webm"))}
            with suppress(PermissionError):
                app.act(action, name, draw.randbytes(draw.randint(1, 99)))
            if action in ENDS:
                app.open()
            assert app.kept.items() <= app.there().items()
        held.clear()
        app.act(draw.choice(ENDS), ONE, b"")
        app.open()
        assert app.there().keys() - app.kept.keys() <= app.unsaid
        ended += not app.unsaid
    assert ended > 100
