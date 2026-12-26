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
from ritmelli.storage.shelf.file import Shelf, WaitingFile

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


def _seen(path: Path, /) -> WaitingFile | None:
    if not path.is_file():
        return None
    found = path.stat()
    return WaitingFile(path.name, found.st_size, found.st_mtime_ns)


def _listed(path: Path, /) -> WaitingFile | None:
    """With the time of now, so a copy put back from a backup is not the one listed."""
    with suppress(OSError):
        os.utime(path)
    return _seen(path)


def _cited(now: Opened, /) -> set[str]:
    aside = _names(row for row in now.shelf.aside if isinstance(row, dict))
    return now.cited | _names(now.shelf.records) | aside


def _save(now: Opened, tries: float = disk.TRIES, /) -> None:
    disk.write(now.here / NAME, file.data(now.shelf), tries)
    now.saved = now.shelf


def _catch_up(now: Opened, tries: float = disk.TRIES, /) -> None:
    """The disk says that a record left before its file goes: one that comes back at the
    next start needs its file. On a full disk, the file goes first and makes room."""
    try:
        _save(now, tries)
    except OSError as error:
        if error.errno != ENOSPC:
            raise


def _delete(now: Opened, path: Path, /) -> None:
    """The list has a file only while it waits: one put back later is the person's."""
    listed = [each for each in now.shelf.waiting if each.file == path.name]
    others = tuple(each for each in now.shelf.waiting if each.file != path.name)
    same, behind = not listed or _seen(path) in listed, now.saved != now.shelf
    cited = ntpath.normcase(path.name) in _cited(now)
    if same and not cited and (left := _listed(path)):
        now.shelf = replace(now.shelf, waiting=(*others, left))
        if behind:
            _catch_up(now)
        try:
            path.unlink()
        except OSError:
            _save(now)
            raise
    now.shelf = replace(now.shelf, waiting=others)
    if now.saved != now.shelf:
        _save(now)


def delete_waiting() -> tuple[str, ...]:
    """Deletes each file a delete left waiting. It runs while the app holds none, as it
    opens and as it closes once the sound stopped, and tries each thing once."""
    now = _opened()
    if now.undeletable or not now.shelf.waiting:
        return ()
    cited = _cited(now)
    held: list[WaitingFile] = []
    notes: list[str] = []
    try:
        if now.saved != now.shelf:
            _catch_up(now, 1)
        for each in now.shelf.waiting:
            path = now.here / each.file
            try:
                if each == _seen(path) and ntpath.normcase(each.file) not in cited:
                    path.unlink()
            except OSError as error:
                held.append(each)
                notes.append(f"{LIBRARY}/{each.file} waits for the next start. {error}")
        now.shelf = replace(now.shelf, waiting=tuple(held))
        _save(now, 1)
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
    now.shelf = file.written(now.shelf, rows, names)
    now.files |= _files(now.shelf.records)
    left = () if now.undeletable else effect.waiting
    paths = [_audio(now.here, names.get(record)) for record in left]
    found = [*now.shelf.waiting, *filter(None, map(_listed, filter(None, paths)))]
    kept = [each for each in found if ntpath.normcase(each.file) not in _cited(now)]
    for back in {*now.shelf.waiting} - {*kept}:
        with suppress(OSError):
            os.utime(now.here / back.file)
    now.shelf = replace(now.shelf, waiting=tuple(kept))
    _save(now)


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
