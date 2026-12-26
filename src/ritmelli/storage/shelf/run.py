import ntpath
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, fields, replace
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
    memory[:] = [Opened(here, shelf, files, cited, shelf.blocked or note, {})]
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


def _write(now: Opened, waiting: Iterable[Waiting], /) -> None:
    back = _names(now.shelf.records)
    kept = (each for each in waiting if ntpath.normcase(each.file) not in back)
    now.shelf = replace(now.shelf, waiting=tuple(kept))
    disk.write(now.here / NAME, file.data(now.shelf))


def _delete(now: Opened, path: Path, /) -> None:
    """The file goes only once the disk says that its record left the shelf."""
    shelf = now.shelf
    if disk.read(now.here / NAME) != file.data(shelf):
        _write(now, shelf.waiting)
    aside = _names(row for row in shelf.aside if isinstance(row, dict))
    cited = now.cited | _names(shelf.records) | aside
    left = [each for each in shelf.waiting if each.file == path.name]
    same = all(each == _seen(path) for each in left)
    if same and ntpath.normcase(path.name) not in cited:
        path.unlink(missing_ok=True)
    _write(now, (each for each in shelf.waiting if each not in left))


def delete_waiting() -> tuple[str, ...]:
    """Deletes each file a delete left waiting. It runs while the app holds none: as it
    opens, and as it closes once the sound stopped."""
    now = _opened()
    notes: list[str] = []
    for each in () if now.undeletable else now.shelf.waiting:
        path = _audio(now.here, each.file)
        try:
            if path:
                _delete(now, path)
        except OSError as error:
            notes.append(f"{LIBRARY}/{each.file} waits for the next start. {error}")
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
    left = [seen for path in paths if path and (seen := _seen(path))]
    now.shelf, _ = file.written(now.shelf, rows, names)
    now.files |= _files(now.shelf.records)
    _write(now, (*now.shelf.waiting, *left))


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
