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
LEFT_OUT = "It is left out of the state, and the file keeps it."

type Fields = Mapping[str, tuple[type[Any], str]]


class Opened(NamedTuple):
    path: Path
    fields: Fields
    values: dict[str, Json]
    unknown: dict[str, Json]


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
    for n in count(1):
        beside = path.with_name(f"{BESIDE}-{n}.json")
        if not beside.exists():
            disk.write_bytes(beside, data)
        if disk.read_bytes(beside) == data:
            return


def _ready_to_write(now: Opened, /) -> Opened:
    """The save writes over the file, so what only the file holds is kept first. The
    settings of one that opens join those of the run: another program can have held it
    as the app opened. One that does not open is copied beside, on disk before this
    returns."""
    try:
        data = disk.read_bytes(now.path)
    except FileNotFoundError:
        return now
    match _held(disk.parsed(data)):
        case disk.Unreadable():
            _keep_beside(now.path, data)
            return now
        case values, unknown:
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
    held = _held(disk.read(path))
    if isinstance(held, disk.Unreadable):
        notes.append(
            f"{FILE} does not open ({held.reason}): none of its settings come in this"
            f" run, and the first save keeps it beside, as {BESIDE}-<n>.json"
        )
        state = state.put(replace(state[LibraryState], unread=(FILE,)))
        values, unknown = {}, {}
    else:
        values, unknown = held
    for name, value in {**old_pedal, **choices, **values}.items():
        if name not in fields:
            notes.append(f"setting {name}: no slice has this field. {LEFT_OUT}")
            continue
        try:
            state = _set(state, fields, name, value)
        except ValueError as error:
            notes.append(f"setting {error} {LEFT_OUT}")
    memory[:] = [Opened(path, fields, values, unknown)]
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
    now = memory[0] = _ready_to_write(now)
    disk.write(now.path, {"version": VERSION, "values": now.values, **now.unknown})
