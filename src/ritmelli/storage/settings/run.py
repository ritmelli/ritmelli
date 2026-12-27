import os
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import replace
from itertools import count, pairwise
from pathlib import Path
from typing import Any, NamedTuple, get_type_hints

from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Emit, Rejected, State, message, runs
from ritmelli.kernel.codec import Json, decode
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveSettings
from ritmelli.storage.legacy import config, pedal
from ritmelli.storage.legacy.folder import LIBRARY

NAME = "settings.json"
FILE = f"{LIBRARY}/{NAME}"
BESIDE = "settings.unopened"
VERSION = 1
LEFT_OUT = "It is left out of the state, and the file keeps it."

type Fields = Mapping[str, tuple[type[Any], str]]
type Settings = tuple[dict[str, Json], dict[str, Json]]


class Opened(NamedTuple):
    path: Path
    fields: Fields
    values: dict[str, Json]
    unknown: dict[str, Json]
    known: disk.Held
    theirs: Settings
    refused: bool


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


def _settings(held: disk.Held, /) -> Settings | disk.Unreadable:
    data = disk.parsed(held)
    if not isinstance(data, disk.Unreadable | None):
        data = disk.versioned(data, VERSION, {"values": dict})
    match data:
        case disk.Unreadable():
            return data
        case {"values": dict(values), **unknown}:
            return values, unknown
        case _:
            return {}, {}


def _theirs(now: Opened, looks: Sequence[disk.Held], /) -> Settings:
    """What another program has in the file, after the looks of a save. A look that is
    refused, one that finds what the look before it found, or the bytes the run knows,
    and a file that does not open change nothing."""
    theirs = now.theirs
    read = (held for held in looks if not isinstance(held, disk.Unreadable))
    for seen, held in pairwise((now.known, *read)):
        settings = theirs if held == seen else _settings(held)
        if not isinstance(settings, disk.Unreadable):
            theirs = settings
    return theirs


def _beside(now: Opened, held: disk.Held, /) -> Path | None:
    """The free name for a file that the run neither opened nor wrote. None: the file is
    of the run, or another name has it already."""
    if held == now.known:
        return None
    names = (now.path.with_name(f"{BESIDE}-{n}.json") for n in count(1))
    while (there := disk.contents(beside := next(names))) is not None:
        unread = isinstance(there, disk.Unreadable)
        if beside.samefile(now.path) if unread else there == held:
            return None
    return beside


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
    held = disk.contents(path, disk.TRIES)
    settings = _settings(held)
    if isinstance(settings, disk.Unreadable):
        notes.append(
            f"{FILE} does not open ({settings.reason}):"
            " none of its settings come in this run, and the first save keeps it beside"
        )
        state = state.put(replace(state[LibraryState], unread=(FILE,)))
        values, unknown, known = {}, {}, settings
    else:
        values, unknown, known = *settings, held
    for name, value in {**old_pedal, **choices, **values}.items():
        if name not in fields:
            notes.append(f"setting {name}: no slice has this field. {LEFT_OUT}")
            continue
        try:
            state = _set(state, fields, name, value)
        except ValueError as error:
            notes.append(f"setting {error} {LEFT_OUT}")
    refused = isinstance(held, disk.Unreadable)
    memory[:] = [Opened(path, fields, values, unknown, known, ({}, {}), refused)]
    return state, tuple(notes)


def _refusal(held: disk.Held, read: disk.Held, /) -> str | None:
    """Why a run that opened with none of the settings does not go over the file now."""
    if isinstance(held, disk.Unreadable):
        return held.reason
    return None if held == read else f"{FILE} changed as it was saved"


def _saved(now: Opened, /) -> Opened:
    """The run after the save. The file may have settings that a run that opened with
    none of them lacks: such a run goes over the file only once another name has it,
    and only while the file is the one it read."""
    unopened = isinstance(now.known, disk.Unreadable)
    held = [disk.contents(now.path, disk.TRIES if unopened and not now.refused else 1)]
    lacking = list[bytes]()
    if unopened and (why := _refusal(held[0], held[0])):
        raise PermissionError(why)
    theirs = _theirs(now, held)
    values, unknown = {**theirs[0], **now.values}, {**theirs[1], **now.unknown}
    data = disk.encoded({**unknown, "version": VERSION, "values": values})

    def copy(looks: Sequence[disk.Held], /) -> None:
        for each in looks:
            if isinstance(each, bytes) and (beside := _beside(now, each)):
                disk.write_bytes(beside, each)

    def look() -> None:
        """A link keeps the file with no read and no room on the disk. One held against
        the swap gets none that it does not need."""
        held.append(disk.contents(now.path))
        if unopened:
            if why := _refusal(held[-1], held[0]):
                raise PermissionError(why)
            return
        lacking[:] = [each for each in held[-1:] if isinstance(each, bytes)]
        with suppress(OSError):
            if beside := _beside(now, held[-1]):
                os.replace(now.path, now.path)
                os.link(now.path, beside)
            lacking.clear()

    if unopened:
        copy(held)
    disk.write_bytes(now.path, data, look)
    with suppress(OSError):
        copy(lacking)
    return now._replace(known=data, theirs=_theirs(now, held))


@runs(SaveSettings, rail="storage")
def save_settings(effect: SaveSettings, _emit: Emit, /) -> None:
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
    memory[0] = _saved(now)
