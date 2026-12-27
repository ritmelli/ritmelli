import ntpath
import os
import time
from collections.abc import Iterable, Mapping
from contextlib import suppress
from dataclasses import asdict, dataclass, fields, replace
from errno import ENOSPC
from functools import cached_property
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
    FindAudio,
    SaveShelf,
)
from ritmelli.storage.legacy import library
from ritmelli.storage.legacy.folder import LIBRARY
from ritmelli.storage.saves import Saves
from ritmelli.storage.shelf import file
from ritmelli.storage.shelf.file import Shelf, WaitingFile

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
    on_disk: tuple[WaitingFile, ...]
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
    blocked = shelf.blocked or note
    memory[:] = [Opened(here, saves, shelf, files, cited, blocked, {}, shelf.waiting)]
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


def _seen(path: Path, /) -> WaitingFile | None:
    at = path.stat() if path.is_file() else None
    return at and WaitingFile(path.name, at.st_size, at.st_mtime_ns, at.st_ino)


def _named(now: Opened, /) -> set[str]:
    aside = _names(row for row in now.shelf.aside if isinstance(row, dict))
    return now.cited | _names(now.shelf.records) | aside


@dataclass
class _Downloads:
    rows: Iterable[Mapping[str, Json]]

    @cached_property
    def videos(self) -> set[str] | None:
        """None means a link that names no video may be of any song."""
        videos: set[str] = set()
        for row in self.rows:
            ref = str(row["ref"])
            if "/" in ref:
                return None
            videos.add(ntpath.normcase(ref.partition(":")[2]))
        return videos

    def may_need(self, each: WaitingFile, /) -> bool:
        videos = self.videos
        return videos is None or ntpath.normcase(each.file).rpartition(".")[0] in videos


def _let_go(
    now: Opened, named: set[str], downloads: _Downloads, each: WaitingFile, /
) -> None:
    if downloads.may_need(each):
        return
    path = now.here / each.file
    if ntpath.normcase(each.file) not in named and _seen(path) == each:
        path.unlink()
    others = tuple(other for other in now.shelf.waiting if other != each)
    now.shelf = replace(now.shelf, waiting=others)


def delete_waiting() -> tuple[str, ...]:
    """As the app opens, and as it closes once the sound let go of each file."""
    now = _opened()
    named = _named(now)
    downloads = _Downloads(now.shelf.downloads)
    notes: list[str] = []
    for each in () if now.undeletable or now.refused else now.shelf.waiting:
        try:
            _let_go(now, named, downloads, each)
        except OSError as error:
            notes.append(f"{LIBRARY}/{each.file} waits for the next start. {error}")
    return tuple(notes)


def _delete(now: Opened, path: Path, /) -> None:
    """Only a full disk needs the space before the shelf can be saved."""
    if now.refused in (None, ENOSPC):
        downloads = _Downloads(now.shelf.downloads)
        for each in now.shelf.waiting:
            if each.file == path.name:
                _let_go(now, _named(now), downloads, each)


def _keep_unsaid(now: Opened, named: set[str], asked: _Downloads, /) -> None:
    """Change the date in NTFS ticks so a stale entry cannot delete a wanted file."""
    for each in now.on_disk:
        path = now.here / each.file
        if ntpath.normcase(each.file) in named or asked.may_need(each):
            with suppress(OSError):
                if _seen(path) == each:
                    stamp = time.time_ns() // 100 * 100
                    os.utime(path, ns=(stamp, stamp))
                    dated = replace(each, modified=stamp)
                    rows = [dated if e == each else e for e in now.shelf.waiting]
                    now.shelf = replace(now.shelf, waiting=tuple(rows))


def _delete_copy(
    now: Opened,
    copy: Path,
    named: set[str],
    downloads: _Downloads,
    waiting: dict[str, WaitingFile],
    /,
) -> None:
    """A copy that the disk refuses to delete stays, and nothing fails."""
    waits = ntpath.normcase(copy) in now.pending
    name = ntpath.normcase(copy.name)
    if now.undeletable or waits or name in named:
        return
    with suppress(OSError):
        if entry := waiting.get(name):
            _let_go(now, named, downloads, entry)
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
    now.shelf, data = file.written(now.shelf, rows, now.files, asked, effect.ended)
    now.files |= _files(now.shelf.records)
    waiting = {ntpath.normcase(each.file): each for each in now.shelf.waiting}
    for record in effect.waiting:
        path = _audio(now.here, now.files.get(record))
        with suppress(OSError):
            if path and (seen := _seen(path)):
                waiting.setdefault(ntpath.normcase(path.name), seen)
    named = _named(now)
    kept = tuple(e for name, e in waiting.items() if name not in named)
    now.shelf = replace(now.shelf, waiting=kept)
    if kept:
        data["waiting"] = [asdict(each) for each in kept]
    gets = effect.shelf, _files(now.shelf.records), left(file.STARTS)
    try:
        now.saves.write(data, gets, emit)
    except OSError as error:
        now.refused = error.errno
        _keep_unsaid(now, named, _Downloads(asked))
        raise
    now.refused, now.on_disk = None, kept
    downloads = _Downloads(now.shelf.downloads)
    for each in copies:
        _delete_copy(now, now.here / each.name, named, downloads, waiting)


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
