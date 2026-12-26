from collections.abc import Mapping, Sequence
from dataclasses import replace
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

NAME = "settings.json"
FILE = f"{LIBRARY}/{NAME}"
BESIDE = "settings.unopened"
VERSION = 1
WAIT = int(disk.TRIES)
LEFT_OUT = "It is left out of the state, and the file keeps it."

type Fields = Mapping[str, tuple[type[Any], str]]


class Opened(NamedTuple):
    path: Path
    fields: Fields
    values: dict[str, Json]
    unknown: dict[str, Json]
    unread: bool
    tries: int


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


def _held(
    data: Json | disk.Unreadable | None, /
) -> tuple[dict[str, Json], dict[str, Json]] | disk.Unreadable:
    if not isinstance(data, disk.Unreadable | None):
        data = disk.versioned(data, VERSION, {"values": dict})
    match data:
        case disk.Unreadable():
            return data
        case {"version": _, "values": dict(values), **unknown}:
            return values, unknown
        case _:
            return {}, {}


def _keep_beside(path: Path, data: bytes, /) -> None:
    names = (path.with_name(f"{BESIDE}-{n}.json") for n in count(1))
    mine = (each for each in names if not each.exists() or each.read_bytes() == data)
    disk.write_bytes(next(mine), data)


def _ready_to_write(now: Opened, /) -> Opened:
    """The save writes over the file, so one that does not open, or did not as the app
    opened, is copied beside first, on disk before this returns. The settings of one
    that opens join those of the run, which win. One refused for the whole wait is not
    waited for again, so the saves do not hold the shelf and the closing."""
    try:
        data = disk.read_bytes(now.path, now.tries)
    except FileNotFoundError:
        return now
    except PermissionError:
        memory[0] = now._replace(tries=1)
        raise
    held = _held(disk.parsed(data))
    if now.unread or isinstance(held, disk.Unreadable):
        _keep_beside(now.path, data)
    if isinstance(held, disk.Unreadable):
        return now
    values, unknown = held
    return now._replace(values={**values, **now.values}, unknown=unknown)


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
    held = _held(disk.read(path, WAIT))
    if isinstance(held, disk.Unreadable):
        notes.append(
            f"{FILE} does not open ({held.reason}):"
            " none of its settings come in this run, and the first save copies it beside"
        )
        state = state.put(replace(state[LibraryState], unread=(FILE,)))
        values, unknown, unread = {}, {}, True
    else:
        values, unknown, unread = *held, False
    for name, value in {**old_pedal, **choices, **values}.items():
        if name not in fields:
            notes.append(f"setting {name}: no slice has this field. {LEFT_OUT}")
            continue
        try:
            state = _set(state, fields, name, value)
        except ValueError as error:
            notes.append(f"setting {error} {LEFT_OUT}")
    memory[:] = [Opened(path, fields, values, unknown, unread, WAIT)]
    return state, tuple(notes)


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
    now = memory[0] = _ready_to_write(now)._replace(unread=False, tries=WAIT)
    disk.write(now.path, {"version": VERSION, "values": now.values, **now.unknown})
