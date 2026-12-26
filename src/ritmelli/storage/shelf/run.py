import ntpath
import os
from collections.abc import Iterable, Mapping
from contextlib import suppress
from dataclasses import asdict, dataclass, fields, replace
from errno import ENOSPC
from pathlib import Path, PureWindowsPath

from ritmelli.features.library.state import LibraryState, Record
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
from ritmelli.storage.shelf import file
from ritmelli.storage.shelf.file import Shelf, Waiting

NAME = "shelf.json"
OLD = "library.json"
FIELDS = {each.name for each in fields(Record)}
OPTIONAL = dict.fromkeys(("duration", "youtube_id", "thumb", "channel"))


@dataclass
class Opened:
    here: Path
    shelf: Shelf
    files: dict[str, str]
    cited: set[str]
    undeletable: str | None
    pending: dict[str, Path]
    saved: Shelf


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
    memory[:] = [Opened(here, shelf, files, cited, shelf.blocked or note, {}, shelf)]
    shown = replace(state[LibraryState], shelf=tuple(records), unread=tuple(unread))
    return state.put(shown), (*notes, *delete_waiting())


def _opened() -> Opened:
    if not memory:
        raise RuntimeError("storage is not opened: call opened(folder, state) first")
    return memory[0]


def _seen(path: Path, /) -> Waiting | None:
    if not path.is_file():
        return None
    found = path.stat()
    return Waiting(path.name, found.st_size, found.st_mtime_ns)


def _write(
    now: Opened, waiting: Iterable[Waiting], tries: float = disk.TRIES, /
) -> None:
    now.shelf = replace(now.shelf, waiting=tuple(waiting))
    disk.write(now.here / NAME, file.data(now.shelf), tries)
    now.saved = now.shelf


def _catch_up(now: Opened, tries: float = disk.TRIES, /) -> None:
    """The disk says that a record left before its file goes: one that comes back at the
    next start needs its file. On a full disk, the file goes first and makes room."""
    if now.saved is not now.shelf:
        try:
            _write(now, now.shelf.waiting, tries)
        except OSError as error:
            if error.errno != ENOSPC:
                raise


def _unlink(now: Opened, path: Path, /) -> None:
    shelf = now.shelf
    aside = _names(row for row in shelf.aside if isinstance(row, dict))
    cited = now.cited | _names(shelf.records) | aside
    left = [each for each in shelf.waiting if each.file == path.name]
    if left == [_seen(path)] and ntpath.normcase(path.name) not in cited:
        path.unlink()


def _delete(now: Opened, path: Path, /) -> None:
    """The list on the disk loses the file at the next write: one more write for each
    delete dries the sound."""
    _catch_up(now)
    full = now.saved is not now.shelf
    _unlink(now, path)
    left = tuple(each for each in now.shelf.waiting if each.file != path.name)
    now.shelf = replace(now.shelf, waiting=left)
    if full:
        _write(now, left)


def delete_waiting() -> tuple[str, ...]:
    """Deletes each file a delete left waiting. It runs while the app holds none, as it
    opens and as it closes once the sound stopped, and tries each thing once."""
    now = _opened()
    if now.undeletable or (now.saved is now.shelf and not now.shelf.waiting):
        return ()
    held: list[Waiting] = []
    notes: list[str] = []
    try:
        _catch_up(now, 1)
        for each in now.shelf.waiting:
            try:
                _unlink(now, now.here / each.file)
            except OSError as error:
                held.append(each)
                notes.append(f"{LIBRARY}/{each.file} waits for the next start. {error}")
        if now.shelf.waiting:
            _write(now, held, 1)
    except OSError as error:
        notes.append(f"{LIBRARY}/{NAME} is not saved. {error}")
    return tuple(notes)


@runs(SaveShelf, rail="storage")
def save_shelf(effect: SaveShelf, _emit: Emit, /) -> None:
    now = _opened()
    if now.shelf.blocked:
        raise RuntimeError(now.shelf.blocked)
    for each in effect.files:
        if _audio(now.here, each.name) is None:
            raise ValueError(
                f"AudioFile({each.record}): {each.name} is not a bare file name"
                f" in {now.here}."
            )
    names = now.files | {each.record: each.name for each in effect.files}
    rows = [asdict(record) for record in effect.shelf]
    paths = [_audio(now.here, names.get(record)) for record in effect.deleted]
    waiting = [seen for path in paths if path and (seen := _seen(path))]
    now.shelf, _ = file.written(now.shelf, rows, names)
    now.files |= _files(now.shelf.records)
    back = _names(now.shelf.records)
    for each in now.shelf.waiting:
        if ntpath.normcase(each.file) not in back:
            waiting.append(each)
        else:
            with suppress(OSError):
                os.utime(now.here / each.file)
    _write(now, waiting)


@runs(FindAudio, rail="storage")
def find_audio(effect: FindAudio, emit: Emit, /) -> None:
    now = _opened()
    path = _audio(now.here, _files(now.shelf.records).get(effect.record))
    if path and path.is_file():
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
