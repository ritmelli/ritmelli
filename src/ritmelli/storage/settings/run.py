from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from typing import Any, NamedTuple, get_type_hints

from ritmelli.kernel import Emit, Rejected, State, message, runs
from ritmelli.kernel.codec import Json, decode
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveSettings
from ritmelli.storage.legacy import config, pedal
from ritmelli.storage.legacy.folder import LIBRARY
from ritmelli.storage.saves import Saves

NAME = "settings.json"
VERSION = 1
LEFT_OUT = "It is left out of the state, and the file keeps it."

type Fields = Mapping[str, tuple[type[Any], str]]


class Opened(NamedTuple):
    saves: Saves[dict[str, object]]
    fields: Fields
    first: dict[str, object]
    values: dict[str, Json]
    unknown: dict[str, Json]
    blocked: str | None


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


def _read(path: Path, /) -> tuple[dict[str, Json], dict[str, Json], str | None]:
    data = disk.read(path)
    if not isinstance(data, disk.Unreadable | None):
        data = disk.versioned(data, VERSION, {"values": dict})
    match data:
        case disk.Unreadable(reason):
            return {}, {}, reason
        case {"version": _, "values": dict(values), **others}:
            return values, others, None
        case _:
            return {}, {}, None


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
    values, unknown, blocked = _read(path)
    if blocked is not None:
        notes.append(
            f"{LIBRARY}/{NAME} is blocked ({blocked}):"
            " none of its settings come in this run, and none is saved"
        )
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
    memory[:] = [Opened(saves, fields, first, values, unknown, blocked)]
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
    own."""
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
    if now.blocked is not None:
        raise RuntimeError(
            f"{LIBRARY}/{NAME} is blocked in this run ({now.blocked}):"
            " no setting is saved"
        )
    now.values[effect.name] = effect.value
    chosen = _taken(now.fields, now.values)
    written: dict[str, Json] = {}
    seen = ""

    def merged() -> bytes:
        nonlocal seen, written
        found, _, unread = _read(now.saves.path)
        if unread is None and repr(found) != seen:
            seen, now.saves.kept = repr(found), now.first | _taken(now.fields, found)
        written = {**found, **now.values}
        return disk.encoded({"version": VERSION, "values": written, **now.unknown})

    now.saves.write(merged, lambda: now.saves.kept | chosen, emit)
    now.saves.kept = now.first | _taken(now.fields, written)
