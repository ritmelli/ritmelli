from collections.abc import Mapping, Sequence
from dataclasses import replace
from itertools import pairwise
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
type Settings = tuple[dict[str, Json], dict[str, Json]]


class Opened(NamedTuple):
    saves: Saves
    fields: Fields
    values: dict[str, Json]
    base: Mapping[str, object]
    unknown: dict[str, Json]
    known: disk.Held
    theirs: Settings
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
    """An unchanged file leaves an edit seen during the last swap pending."""
    theirs = now.theirs
    read = (held for held in looks if not isinstance(held, disk.Unreadable))
    for seen, held in pairwise((now.known, *read)):
        settings = theirs if held == seen and held is not None else _settings(held)
        if not isinstance(settings, disk.Unreadable):
            theirs = settings
    return theirs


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
    held = disk.contents(path)
    match _settings(held):
        case disk.Unreadable(reason):
            notes.append(
                f"{LIBRARY}/{NAME} is blocked ({reason}):"
                " none of its settings come in this run, and none is saved"
            )
            values, unknown, blocked = {}, {}, reason
        case values, unknown:
            blocked = None
    for name, value in {**old_pedal, **choices, **values}.items():
        if name not in fields:
            notes.append(f"setting {name}: no slice has this field. {LEFT_OUT}")
            continue
        try:
            state = _set(state, fields, name, value)
        except ValueError as error:
            notes.append(f"setting {error} {LEFT_OUT}")
    used = {name: getattr(state[kind], at) for name, (kind, at) in fields.items()}
    legacy = old_pedal | choices
    base = {n: legacy.get(n, getattr(k(), at)) for n, (k, at) in fields.items()}
    saves = Saves(path, used)
    memory[:] = [Opened(saves, fields, values, base, unknown, held, ({}, {}), blocked)]
    return state, tuple(notes)


def _effective(now: Opened, values: dict[str, Json]) -> dict[str, object]:
    gets = dict(now.base)
    for name in set(values).intersection(now.fields):
        kind, at = now.fields[name]
        fitted = decode(kind, {at: values[name]})
        gets[name] = getattr(kind() if isinstance(fitted, Rejected) else fitted, at)
    return gets


def _unchanged(old: dict[str, Json], seen: dict[str, Json]) -> dict[str, Json]:
    return {k: seen[k] for k, v in old.items() if k in seen and v == seen[k]}


@runs(SaveSettings, rail="storage")
def save_settings(effect: SaveSettings, emit: Emit, /) -> None:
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
    path = now.saves.path
    held = [disk.contents(path)]
    theirs = _theirs(now, held)
    values, unknown = {**theirs[0], **now.values}, {**theirs[1], **now.unknown}
    data = disk.encoded({**unknown, "version": VERSION, "values": values})
    with now.saves.saving(_effective(now, values), emit):
        try:
            disk.write_bytes(path, data, lambda: held.append(disk.contents(path)))
        except OSError:
            seen = _theirs(now, held)
            if seen is not now.theirs:
                now.saves.kept = _effective(now, seen[0])
                kept, extra = map(_unchanged, now.theirs, seen)
                memory[0] = now._replace(known=None, theirs=(kept, extra))
            raise
    memory[0] = now._replace(known=data, theirs=_theirs(now, held))
