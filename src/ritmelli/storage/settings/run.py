import os
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import replace
from functools import cache
from itertools import count
from pathlib import Path
from typing import Any, NamedTuple, get_type_hints

from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Emit, Rejected, State, message, runs
from ritmelli.kernel.codec import Json, decode
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveSettings
from ritmelli.storage.legacy import config, pedal
from ritmelli.storage.legacy.folder import LIBRARY
from ritmelli.storage.saves import Saves

NAME = "settings.json"
FILE = f"{LIBRARY}/{NAME}"
VERSION = 1
LEFT_OUT = "It is left out of the state, and the file keeps it."

type Fields = Mapping[str, tuple[type[Any], str]]


class Opened(NamedTuple):
    saves: Saves[dict[str, object]]
    fields: Fields
    first: dict[str, object]
    values: dict[str, Json]
    unknown: dict[str, Json]
    known: disk.Content


memory: list[Opened] = []


def _set(state: State, fields: Fields, name: str, value: Json, /) -> State:
    kind, field = fields[name]
    fitted = decode(kind, {field: value})
    if isinstance(fitted, Rejected):
        said = message("ritmelli.kernel", fitted.key, **fitted.params)
        raise ValueError(f"{name}: {said.text}")
    return state.put(replace(state[kind], **{field: getattr(fitted, field)}))


def _choices(folder: Path, /) -> dict[str, float | bool | str] | disk.Unreadable:
    match disk.read(folder / LIBRARY / "config.json"):
        case None:
            return {}
        case disk.Unreadable() as unreadable:
            return unreadable
        case data:
            found = config.values(data)
    return disk.Unreadable("it is not a JSON object") if found is None else found


def _old_pedal(folder: Path, /) -> dict[str, float | str] | disk.Unreadable:
    match disk.read(folder / LIBRARY / pedal.NAME):
        case disk.Unreadable() as unreadable:
            return unreadable
        case data:
            return pedal.values(data)


def _read(
    content: disk.Content, /
) -> tuple[dict[str, Json], dict[str, Json], str | None]:
    data = disk.parsed(content)
    if not isinstance(data, disk.Unreadable | None):
        data = disk.versioned(data, VERSION, {"values": dict})
    match data:
        case disk.Unreadable(reason):
            return {}, {}, reason
        case {"version": _, "values": dict(values), **others}:
            return values, others, None
        case _:
            return {}, {}, None


class Copies:
    """What one save puts beside the file at path. known needs no copy. It is Unreadable
    until a save goes well in a run that opened none of the settings."""

    def __init__(self, path: Path, known: disk.Content, /) -> None:
        self.path, self.added = path, list[Path]()
        self.safe, self.left = [known], list[bytes]()
        self.unopened = isinstance(known, disk.Unreadable)
        self.read_once = cache(disk.contents)

    def keep(self, content: disk.Content, /) -> None:
        """Runs right before each swap, with what its try read. A program that holds the
        file refuses its swap with itself, so a save that waits makes no copy. A copy
        that the system tells nothing of is another file. On a disk with no links, left
        has the copy to write after the swap. A run that opened none of the settings
        writes it before, and the next try swaps, once it read the file again."""
        self.left.clear()
        if self.unopened and isinstance(content, disk.Unreadable):
            raise PermissionError(content.reason)
        if content in self.safe:
            return
        read = [content] if isinstance(content, bytes) else []
        with suppress(FileNotFoundError):
            os.replace(self.path, self.path)
            copies = [*self.path.parent.glob("settings.unopened-*.json"), *self.added]
            for copy in copies:
                with suppress(OSError):
                    if copy.samefile(self.path):
                        return
            if not any(self.read_once(copy) in read for copy in copies):
                try:
                    self.add()
                    return
                except OSError:
                    self.left.extend(read)
            if self.unopened:
                for each in self.left:
                    self.add(each)
                self.safe.extend(read)
                raise PermissionError(f"the save ended as {FILE} got its copy")

    def add(self, content: bytes | None = None, /) -> None:
        """Writes content to a new file. With none, gives the file at path one more
        name, which needs neither a read nor room on the disk. Both fail on a name that
        is taken, whatever has it, and then the next number comes."""
        for n in count(1):
            beside = self.path.with_name(f"settings.unopened-{n}.json")
            with suppress(FileExistsError):
                if content is None:
                    os.link(self.path, beside)
                else:
                    disk.create(beside, content)
                self.added.append(beside)
                return


def opened(
    folder: Path, slices: Sequence[type[object]], state: State, /
) -> tuple[State, tuple[str, ...]]:
    fields = {
        f"{kind.__module__.split('.')[2]}.{field}": (kind, field)
        for kind in slices
        for field in get_type_hints(kind)
    }
    notes: list[str] = []
    choices = _choices(folder)
    if isinstance(choices, disk.Unreadable):
        notes.append(
            f"{LIBRARY}/config.json is unreadable ({choices.reason}):"
            " none of its choices come in this run, and it is kept as it is"
        )
        choices = {}
    old_pedal = _old_pedal(folder)
    if isinstance(old_pedal, disk.Unreadable):
        notes.append(
            f"{LIBRARY}/{pedal.NAME} is unreadable ({old_pedal.reason}):"
            " the voice and the speaker pitch it holds do not come in this run,"
            " and it is kept as it is"
        )
        old_pedal = {}
    path = folder / LIBRARY / NAME
    known = content = disk.contents(path, disk.TRIES)
    values, unknown, unread = _read(content)
    if unread is not None:
        known = disk.Unreadable(unread)
        notes.append(
            f"{FILE} does not open ({unread}):"
            " none of its settings come in this run, and the first save keeps it beside"
        )
        state = state.put(replace(state[LibraryState], unread=(FILE,)))
    old = {**old_pedal, **choices}
    for name, value in {**old, **values}.items():
        if name not in fields:
            notes.append(f"setting {name}: no slice has this field. {LEFT_OUT}")
            continue
        try:
            state = _set(state, fields, name, value)
        except ValueError as error:
            notes.append(f"setting {error} {LEFT_OUT}")
    first = {name: getattr(State()[kind], at) for name, (kind, at) in fields.items()}
    first |= _taken(fields, old)
    saves = Saves(path, first | _taken(fields, values), disk.TRIES * disk.STEP)
    if isinstance(content, disk.Unreadable):
        saves.kept = {}
    memory[:] = [Opened(saves, fields, first, values, unknown, known)]
    return state, tuple(notes)


def _taken(fields: Fields, values: Mapping[str, Json], /) -> dict[str, object]:
    """What a start takes from values: the default for one that does not fit."""
    taken: dict[str, object] = {}
    for name, value in values.items():
        if name in fields:
            kind, field = fields[name]
            state = State()
            with suppress(ValueError):
                state = _set(state, fields, name, value)
            taken[name] = getattr(state[kind], field)
    return taken


@runs(SaveSettings, rail="storage")
def save_settings(effect: SaveSettings, emit: Emit, /) -> None:
    """A setting that another program added to the file since the app opened it stays
    there. The next start gets it, and not what this run uses, until the app saves its
    own. A file that the run neither opened nor wrote last gets a copy beside it when a
    save goes over it, and no save deletes a copy."""
    if not memory:
        raise RuntimeError(
            "storage is not opened: SaveSettings came before storage.settings.run.opened"
        )
    now = memory[0]
    if effect.name not in now.fields:
        raise ValueError(
            f"SaveSettings({effect.name!r}): no slice has the field {effect.name}."
            " Name it <feature>.<field>, as in catalog/."
        )
    _set(State(), now.fields, effect.name, effect.value)
    now.values[effect.name] = effect.value
    chosen = _taken(now.fields, now.values)
    copies = Copies(now.saves.path, now.known)
    made: list[tuple[disk.Content, dict[str, Json], bytes]] = []
    seen = ""

    def merged() -> bytes:
        """Until a reading tells what a start gets, a refused one ends the save."""
        nonlocal seen
        content = disk.contents(now.saves.path)
        refused = isinstance(content, disk.Unreadable)
        if refused and not now.saves.kept:
            raise PermissionError(content.reason)
        found, more, _ = _read(content)
        if not refused and (text := repr(found)) != seen:
            seen, now.saves.kept = text, now.first | _taken(now.fields, found)
        written = {**found, **now.values}
        rest = {**more, **now.unknown}
        data = disk.encoded({"version": VERSION, "values": written, **rest})
        made[:] = [(content, written, data)]
        return data

    def keep() -> None:
        copies.keep(made[0][0])

    now.saves.write(merged, lambda: now.saves.kept | chosen, emit, keep)
    [(_, written, data)] = made
    now.saves.kept = now.first | _taken(now.fields, written)
    memory[0] = now._replace(known=data)
    for each in copies.left:
        with suppress(OSError):
            copies.add(each)
