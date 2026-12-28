import ntpath
import os
import time
from collections.abc import Iterable, Mapping
from contextlib import suppress
from dataclasses import asdict, dataclass, fields, replace
from errno import ENOSPC
from pathlib import Path, PureWindowsPath
from tempfile import mkdtemp

from ritmelli.features.library.state import DownloadAsked, LibraryState, Record
from ritmelli.kernel import Emit, State, message, runs
from ritmelli.kernel.codec import Json, decode
from ritmelli.storage import disk
from ritmelli.storage.effects import (
    AudioFound,
    AudioMissing,
    AudioReleased,
    DeleteAudio,
    FindAudio,
    SaveShelf,
)
from ritmelli.storage.legacy import library
from ritmelli.storage.legacy.folder import LIBRARY
from ritmelli.storage.saves import Saves
from ritmelli.storage.shelf import file
from ritmelli.storage.shelf.file import Shelf

NAME = "shelf.json"
OLD = "library.json"
FIELDS = {each.name for each in fields(Record)}
OPTIONAL = dict.fromkeys(("duration", "youtube_id", "thumb", "channel"))


@dataclass
class Opened:
    here: Path
    saves: Saves
    shelf: Shelf
    files: dict[str, str]
    cited: set[str]
    undeletable: str | None
    pending: dict[str, Path]
    waiting: dict[str, file.WaitingFile]
    on_disk: Shelf
    refused: int | None = None


memory: list[Opened] = []


def _split(
    where: str, rows: Json, notes: list[str], /
) -> tuple[list[dict[str, Json]], list[Record], list[Json]]:
    kept: list[dict[str, Json]] = []
    records: list[Record] = []
    aside: list[Json] = []
    for n, row in enumerate(rows if isinstance(rows, list) else (), 1):
        given = row if isinstance(row, dict) else {}
        fit = {name: value for name, value in given.items() if name in FIELDS}
        match decode(Record, OPTIONAL | fit):
            case Record() as record:
                kept.append(given)
                records.append(record)
            case refused:
                said = message("ritmelli.kernel", refused.key, **refused.params)
                why = said.text if isinstance(row, dict) else "It is not a JSON object."
                notes.append(
                    f"{where}: record {n} ({given.get('id')}) is kept in the file"
                    f" and not shown. {why}"
                )
                aside.append(row)
    return kept, records, aside


def _old(
    here: Path, notes: list[str], unread: list[str], /
) -> tuple[list[dict[str, Json]], str | None]:
    data = disk.read(here / OLD)
    rows = data if isinstance(data, disk.Unreadable) else library.rows(data)
    note = None
    if not isinstance(rows, list):
        if data is not None:
            reason = rows.reason if rows else "it is not a list"
            note = (
                f"{LIBRARY}/{OLD} does not open: {reason}. None of its records come"
                " in this run, and it is kept as it is"
            )
            notes.append(note)
            unread.append(f"{LIBRARY}/{OLD}")
        rows = list[dict[str, Json]]()
    return rows, note


def _shelf(
    here: Path, old: list[dict[str, Json]], notes: list[str], unread: list[str], /
) -> Shelf:
    data = disk.read(here / NAME)
    if data is None or isinstance(data, disk.Unreadable):
        checked = data
    else:
        checked = disk.versioned(
            data, file.VERSION, {"records": list, "imported": list}
        )
    if not isinstance(checked, disk.Unreadable):
        kept, _, aside = _split(
            f"{LIBRARY}/{NAME}", checked and checked["records"], notes
        )
        try:
            shelf = file.opened(checked and {**checked, "records": [*kept]}, old)
        except TypeError:
            checked = disk.Unreadable("its imported holds a list or an object")
        else:
            return replace(shelf, aside=tuple(aside))
    blocked = (
        f"{LIBRARY}/{NAME} does not open: {checked.reason}. It is kept as it is,"
        " and the shelf is not saved in this run"
    )
    notes.append(blocked)
    unread.append(f"{LIBRARY}/{NAME}")
    return file.blocked(old, blocked)


def _files(rows: Iterable[Mapping[str, Json]], /) -> dict[str, str]:
    return {
        str(row["id"]): name for row in rows if isinstance(name := row.get("file"), str)
    }


def _names(rows: Iterable[Mapping[str, Json]], /) -> set[str]:
    return {
        ntpath.normcase(name)
        for row in rows
        if isinstance(name := row.get("file"), str)
    }


def _audio(here: Path, name: str | None, /) -> Path | None:
    return (
        here / name
        if name
        and ":" not in name
        and name != ".."
        and PureWindowsPath(name).name == name
        else None
    )


def opened(folder: Path, state: State, /) -> tuple[State, tuple[str, ...]]:
    here = folder / LIBRARY
    notes: list[str] = []
    unread: list[str] = []
    old, note = _old(here, notes, unread)
    shelf = _shelf(here, _split(f"{LIBRARY}/{OLD}", [*old], notes)[0], notes, unread)
    _, records, _ = _split(f"{LIBRARY}/{NAME}", [*map(dict, shelf.records)], notes)
    files, cited = _files(shelf.records), _names(old)
    saves = Saves(here / NAME, None)
    cited |= _names(row for row in shelf.aside if isinstance(row, dict))
    waiting = {ntpath.normcase(e.file): e for e in shelf.waiting}
    blocked = shelf.blocked or note
    memory[:] = [Opened(here, saves, shelf, files, cited, blocked, {}, waiting, shelf)]
    saves.kept = tuple(records), {**files}, left(file.STARTS)
    shown = replace(state[LibraryState], shelf=tuple(records), unread=tuple(unread))
    return state.put(shown), (*notes, *delete_waiting())


def _opened() -> Opened:
    if not memory:
        raise RuntimeError("storage is not opened: call opened(folder, state) first")
    return memory[0]


def left(but: float | None = None, /) -> tuple[DownloadAsked, ...]:
    """The downloads that the last runs did not end. While the shelf file does not open
    there are none, since no record could be saved."""
    rows = [row for row in _opened().shelf.downloads if row["starts"] != but]
    return tuple(DownloadAsked(str(row["ref"]), str(row["label"])) for row in rows)


def _seen(path: Path, /) -> file.WaitingFile | None:
    at = path.stat() if path.is_file() else None
    return at and file.WaitingFile(path.name, at.st_size, at.st_mtime_ns, at.st_ino)


def _protected(now: Opened, rows: Iterable[Mapping[str, Json]], /) -> set[str]:
    named = now.cited | _names(now.shelf.records)
    videos = {ntpath.normcase(str(row["ref"]).partition(":")[2]) for row in rows}
    if any("\\" in video for video in videos):
        return named.union(now.waiting)
    return named | {name for name in now.waiting if name.rpartition(".")[0] in videos}


def _let_go(now: Opened, name: str, /) -> None:
    each = now.waiting[name]
    path = _audio(now.here, each.file)
    if path and (seen := _seen(path)):
        if seen != each:
            return
        private = Path(mkdtemp(dir=now.here)) / each.file
        try:
            path.rename(private)
            if _seen(private) != each:
                return
            private.unlink()
        finally:
            if os.path.lexists(private):
                path.hardlink_to(private)
                os.unlink(private)
            private.parent.rmdir()
    del now.waiting[name]


def delete_waiting() -> tuple[str, ...]:
    now = _opened()
    if now.undeletable or now.refused:
        return ()
    notes: list[str] = []
    for name in now.waiting.keys() - _protected(now, now.shelf.downloads):
        try:
            _let_go(now, name)
        except OSError as error:
            audio = now.waiting[name].file
            notes.append(f"{LIBRARY}/{audio} waits for the next start. {error}")
    return tuple(notes)


def _delete(now: Opened, path: Path, /) -> None:
    name = ntpath.normcase(path.name)
    if now.refused in (None, ENOSPC) and name in now.waiting:
        if name not in _protected(now, now.shelf.downloads):
            _let_go(now, name)


def _keep_unsaid(now: Opened, wanted: set[str], /) -> None:
    """Change the date in NTFS ticks so a stale entry cannot delete a wanted file."""
    for each in now.on_disk.waiting:
        path, name = now.here / each.file, ntpath.normcase(each.file)
        with suppress(OSError):
            if name in wanted and _seen(path) == each:
                stamp = time.time_ns() // 100 * 100
                os.utime(path, ns=(stamp, stamp))
                now.waiting[name] = replace(each, modified=stamp)


def _delete_copy(now: Opened, copy: Path, protected: set[str], /) -> None:
    """A copy that the disk refuses to delete stays, and nothing fails."""
    waits = ntpath.normcase(copy) in now.pending
    name = ntpath.normcase(copy.name)
    if not (now.undeletable or waits or name in protected):
        with suppress(OSError):
            if name in now.waiting:
                _let_go(now, name)
            else:
                copy.unlink()


def _found(now: Opened, record: str, /) -> Path | None:
    path = _audio(now.here, _files(now.shelf.records).get(record))
    return path if path and path.is_file() else None


@runs(SaveShelf, rail="storage")
def save_shelf(effect: SaveShelf, emit: Emit, /) -> None:
    """A record on the shelf whose file is there keeps it, and the new one goes."""
    now = _opened()
    if now.shelf.blocked:
        raise RuntimeError(now.shelf.blocked)
    for each in effect.files:
        if _audio(now.here, each.name) is None:
            raise ValueError(
                f"AudioFile({each.record}): {each.name} is not a bare file name"
                f" in {now.here}."
            )
    copies = [each for each in effect.files if _found(now, each.record)]
    new = {e.record: {"file": e.name} for e in effect.files if e not in copies}
    rows = [asdict(record) | new.get(record.id, {}) for record in effect.shelf]
    asked = [asdict(each) for each in effect.asked]
    before = _files(now.shelf.records)
    now.shelf, data = file.written(now.shelf, rows, now.files, asked, effect.ended)
    files = _files(now.shelf.records)
    now.files |= files
    for record in (key for key in before if key not in files):
        path = _audio(now.here, before[record])
        with suppress(OSError):
            if path and (seen := _seen(path)):
                now.waiting.setdefault(ntpath.normcase(path.name), seen)
    kept = tuple(e for name, e in now.waiting.items() if name not in now.cited)
    if kept:
        data["waiting"] = [asdict(each) for each in kept]
    gets = effect.shelf, files, left(file.STARTS)
    try:
        now.saves.write(data, gets, emit)
    except OSError as error:
        now.refused = error.errno
        _keep_unsaid(now, _protected(now, asked) - _names(now.on_disk.records))
        raise
    now.shelf = now.on_disk = replace(now.shelf, waiting=kept)
    now.refused = None
    protected = _protected(now, now.shelf.downloads) if copies else set[str]()
    for each in copies:
        _delete_copy(now, now.here / each.name, protected)


@runs(FindAudio, rail="storage")
def find_audio(effect: FindAudio, emit: Emit, /) -> None:
    now = _opened()
    if path := _found(now, effect.record):
        emit(AudioFound(effect, str(path)))
    else:
        emit(AudioMissing(effect))


@runs(DeleteAudio, rail="storage")
def delete_audio(effect: DeleteAudio, _emit: Emit, /) -> None:
    now = _opened()
    if now.undeletable:
        raise RuntimeError(f"no audio file is deleted in this run: {now.undeletable}")
    path = _audio(now.here, now.files.get(effect.record))
    if path is None:
        return
    if effect.in_use:
        now.pending[ntpath.normcase(path)] = path
    else:
        _delete(now, path)


@runs(AudioReleased, rail="storage")
def audio_released(effect: AudioReleased, _emit: Emit, /) -> None:
    now = _opened()
    path = now.pending.pop(ntpath.normcase(effect.stream), None)
    if path:
        _delete(now, path)
