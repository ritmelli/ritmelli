import ntpath
from collections.abc import Iterable, Mapping
from contextlib import suppress
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path, PureWindowsPath

from ritmelli.audio import run as sound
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
    analyzing: str | None = None
    removed: dict[str, Path] = field(default_factory=dict[str, Path])
    waiting: dict[str, Path] = field(default_factory=dict[str, Path])
    pending: dict[str, tuple[str, Path]] = field(
        default_factory=dict[str, tuple[str, Path]]
    )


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
    memory[:] = [Opened(here, saves, shelf, files, cited, shelf.blocked or note)]
    saves.kept = tuple(records), {**files}, left(file.STARTS)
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
    return tuple(DownloadAsked(str(row["ref"]), str(row["label"])) for row in rows)


def _delete(now: Opened, path: Path, /) -> None:
    key = ntpath.normcase(path)
    if key in now.pending or key in map(ntpath.normcase, now.waiting.values()):
        return
    if ntpath.normcase(path.name) not in now.cited | _names(now.shelf.records):
        path.unlink(missing_ok=True)


def _delete_copy(now: Opened, copy: Path, /) -> None:
    """A copy that the disk refuses to delete stays, and nothing fails."""
    aside = _names(row for row in now.shelf.aside if isinstance(row, dict))
    if not (now.undeletable or ntpath.normcase(copy.name) in aside):
        with suppress(OSError):
            _delete(now, copy)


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
    after = _files(now.shelf.records)
    for record, name in before.items():
        if record not in after and (path := _audio(now.here, name)):
            now.removed[record] = path
    now.files |= after
    gets = effect.shelf, after, left(file.STARTS)
    now.saves.write(data, gets, emit)
    for each in copies:
        _delete_copy(now, now.here / each.name)


@runs(FindAudio, rail="storage")
def find_audio(effect: FindAudio, emit: Emit, /) -> None:
    now = _opened()
    path = _found(now, effect.record)
    if effect.lane == "library.analyze":
        now.analyzing = ntpath.normcase(path) if path else None
    if path:
        emit(AudioFound(effect, str(path)))
    else:
        emit(AudioMissing(effect))


@runs(DeleteAudio, rail="storage")
def delete_audio(effect: DeleteAudio, _emit: Emit, /) -> None:
    now = _opened()
    if now.undeletable:
        raise RuntimeError(f"no audio file is deleted in this run: {now.undeletable}")
    record = effect.record
    if not effect.analyzing and (old := now.waiting.pop(record, None)):
        _delete(now, old)
    if path := now.removed.pop(record, None):
        key = ntpath.normcase(path)
        if effect.analyzing and key == now.analyzing:
            now.waiting[record] = path
        busy = effect.in_use and all(r != record for r, _ in now.pending.values())
        if sound.holds(str(path), busy):
            now.pending[key] = record, path
        _delete(now, path)


@runs(AudioReleased, rail="storage")
def audio_released(effect: AudioReleased, _emit: Emit, /) -> None:
    now = _opened()
    key = ntpath.normcase(effect.stream)
    if key in now.pending and not sound.holds(effect.stream, False):
        _, path = now.pending.pop(key)
        _delete(now, path)
