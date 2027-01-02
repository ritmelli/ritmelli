import ntpath
from collections.abc import Iterable, Mapping
from contextlib import suppress
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path, PureWindowsPath

from ritmelli.features.library.state import DownloadAsked, LibraryState, Record
from ritmelli.kernel import Emit, State, message, runs
from ritmelli.kernel.codec import Json, decode
from ritmelli.storage import disk
from ritmelli.storage.effects import (
    AudioFound,
    AudioMissing,
    AudioReleased,
    DeleteAudio,
    EndUndo,
    FindAudio,
    SaveShelf,
)
from ritmelli.storage.legacy import library
from ritmelli.storage.legacy.folder import LIBRARY
from ritmelli.storage.saves import Saves
from ritmelli.storage.shelf import deletions, file
from ritmelli.storage.shelf.file import Shelf

NAME = "shelf.json"
OLD = "library.json"
FIELDS = {each.name for each in fields(Record)}
OPTIONAL = dict.fromkeys(("duration", "youtube_id", "thumb", "channel"))


@dataclass
class Opened:
    here: Path
    saves: Saves[object]
    shelf: Shelf
    files: dict[str, str]
    undo: dict[Path, str]
    cited: set[str]
    undeletable: str | None
    pending: dict[str, Path]
    dates: dict[Path, int | None]
    left_by: dict[Path, str]
    given: dict[Path, str]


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
    saves = Saves[object](here / NAME, None)
    undeletable = shelf.blocked or note
    began = dict.fromkeys(deletions.named(here))
    memory[:] = [
        Opened(here, saves, shelf, files, {}, cited, undeletable, {}, began, {}, {})
    ]
    saves.kept = tuple(records), {**files}, left()
    for audio, date in deletions.left(began):
        _try_delete(memory[0], audio, date)
    shown = replace(state[LibraryState], shelf=tuple(records), unread=tuple(unread))
    return state.put(shown), tuple(notes)


def _opened() -> Opened:
    if not memory:
        raise RuntimeError("storage is not opened: call opened(folder, state) first")
    return memory[0]


def left(but: float | None = None, /) -> tuple[DownloadAsked, ...]:
    """The downloads that the last runs did not end. While the shelf file does not open
    there are none, since no record could be saved."""
    rows = [row for row in _opened().shelf.downloads if row["starts"] != but]
    return tuple(
        DownloadAsked(str(row["ref"]), str(row["label"]), row.get("save") is True)
        for row in rows
    )


def count_start(shown: tuple[Record, ...], /) -> None:
    """Counts this start in each download left, and shown is the shelf as it opened.
    When the write fails the rows stay as they were, so a later save does not count a
    start that asked for nothing."""
    now = _opened()
    shelf, data = file.counted(now.shelf)
    disk.write(now.here / NAME, data)
    now.shelf = shelf
    now.saves.kept = shown, _files(shelf.records), left(file.STARTS)


def _delete(now: Opened, path: Path, date: int | None, /) -> None:
    name, kept = ntpath.normcase(path.name), now.cited | _names(now.shelf.records)
    if not (name in kept or deletions.replaced(path, date)):
        if path in now.undo and (waits := deletions.keep_for_undo(path)):
            now.undo[waits] = now.undo.pop(path)
        else:
            if name.removesuffix(deletions.UNDO) in kept:
                deletions.undo(path)
            path.unlink(missing_ok=True)
        now.given.pop(path, None)
    deletions.end(path)
    now.left_by.pop(path, None)


def _try_delete(now: Opened, path: Path, date: int | None, /) -> None:
    """A file that the disk refuses to delete stays, and nothing fails."""
    aside = _names(row for row in now.shelf.aside if isinstance(row, dict))
    waits = ntpath.normcase(path) in now.pending
    if not (now.undeletable or waits or ntpath.normcase(path.name) in aside):
        with suppress(OSError):
            _delete(now, path, date)


def _undo(now: Opened, effect: SaveShelf, /) -> None:
    back = {each.id for each in effect.shelf} - {each.record for each in effect.files}
    for waits, record in now.undo.items():
        if record in back and waits.stem == now.files[record]:
            with suppress(OSError):
                deletions.undo(waits)


def _begin_deletions(now: Opened, shelf: Iterable[Record], /) -> None:
    kept = {record.id for record in shelf}
    for record, name in _files(now.shelf.records).items():
        if record not in kept and (audio := _audio(now.here, name)):
            now.undo[audio] = record
            now.dates[audio] = deletions.begin(audio)
            now.left_by[audio] = record


def _outgrown(now: Opened, /) -> dict[Path, str]:
    """The files that a record had before its last one, each with its record, once the
    disk has the shelf and the last one is there. Until then, and when the disk refuses
    the look, one of them may be the only copy. Without the date of its delete, nothing
    tells one from a file put over it."""
    older: dict[Path, str] = {}
    if now.undeletable or now.saves.unsaved:
        return older
    for audio, record in now.left_by.items():
        last = now.here / now.files[record]
        if audio != last and now.dates[audio] is not None:
            with suppress(OSError):
                if last.is_file():
                    older[audio] = record
    return older


def _keep_asked(now: Opened, asked: Iterable[DownloadAsked], /) -> None:
    """The download takes the file of its song that is there. A ref that is a link does
    not say which file that is, so each one stays, but not one that its song outgrew. A
    folder that cannot be listed shows none: then only a file that this run knew, or the
    one of the song in a usual format, stays."""
    older = _outgrown(now)
    for each in asked:
        song = each.ref.removeprefix("youtube:")
        usual = {_audio(now.here, f"{song}.{end}") for end in ("webm", "m4a")}
        for audio in {*usual, *now.dates, *deletions.named(now.here)} - older.keys():
            if audio and ("://" in each.ref or audio.stem == song):
                deletions.cancel(audio)


def _found(now: Opened, record: str, /) -> Path | None:
    path = _audio(now.here, _files(now.shelf.records).get(record))
    return path if path and path.is_file() else None


def _resume_deletions(now: Opened, /) -> None:
    for audio in _outgrown(now):
        with suppress(OSError):
            deletions.resume(audio, now.dates[audio])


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
    _undo(now, effect)
    copies = [each for each in effect.files if _found(now, each.record)]
    new = {e.record: {"file": e.name} for e in effect.files if e not in copies}
    rows = [asdict(record) | new.get(record.id, {}) for record in effect.shelf]
    asked = [asdict(each) for each in effect.asked]
    _begin_deletions(now, effect.shelf)
    _keep_asked(now, effect.asked)
    now.shelf, data = file.written(now.shelf, rows, now.files, asked, effect.ended)
    now.files |= _files(now.shelf.records)
    gets = effect.shelf, _files(now.shelf.records), left(file.STARTS)
    whole = disk.encoded(data)
    now.saves.write(lambda: whole, lambda: gets, emit)
    _resume_deletions(now)
    for each in copies:
        _try_delete(now, now.here / each.name, None)


@runs(FindAudio, rail="storage")
def find_audio(effect: FindAudio, emit: Emit, /) -> None:
    now = _opened()
    if path := _found(now, effect.record):
        now.given[path] = effect.record
        emit(AudioFound(effect, str(path)))
    else:
        emit(AudioMissing(effect))


@runs(DeleteAudio, rail="storage")
def delete_audio(effect: DeleteAudio, _emit: Emit, /) -> None:
    now = _opened()
    on_shelf = effect.record in _files(now.shelf.records)
    if now.undeletable and not on_shelf:
        raise RuntimeError(f"no audio file is deleted in this run: {now.undeletable}")
    older = [each for each, by in _outgrown(now).items() if by == effect.record]
    for audio in older:
        if effect.in_use:
            now.pending[ntpath.normcase(audio)] = audio
        else:
            _try_delete(now, audio, now.dates[audio])
    path = _audio(now.here, now.files.get(effect.record))
    if on_shelf or path is None:
        return
    read = path in now.given or effect.record not in now.given.values()
    if effect.in_use and (now.saves.unsaved or read):
        now.pending[ntpath.normcase(path)] = path
    else:
        _delete(now, path, now.dates.get(path))


@runs(EndUndo, rail="storage")
def end_undo(effect: EndUndo, _emit: Emit, /) -> None:
    now = _opened()
    over = [each for each, record in now.undo.items() if record == effect.record]
    for audio in over:
        del now.undo[audio]
    waits = [each for each in over if each.suffix == deletions.UNDO]
    for audio, date in deletions.left(waits):
        _try_delete(now, audio, date)


@runs(AudioReleased, rail="storage")
def audio_released(effect: AudioReleased, _emit: Emit, /) -> None:
    now = _opened()
    path = now.pending.pop(ntpath.normcase(effect.stream), None)
    if path:
        _delete(now, path, now.dates.get(path))
