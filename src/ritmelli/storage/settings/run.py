import json
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from typing import Any, NamedTuple, cast, get_type_hints

from ritmelli.kernel import Emit, Rejected, State, message, runs
from ritmelli.kernel.codec import Json, decode
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveSettings
from ritmelli.storage.legacy import config, pedal
from ritmelli.storage.legacy.folder import LIBRARY
from ritmelli.storage.saves import Saves

NAME = "settings.json"
VERSION = 1
SHAPE = {"values": dict}
LEFT_OUT = "It is left out of the state, and the file keeps it."

type Fields = Mapping[str, tuple[type[Any], str]]
type Settings = tuple[dict[str, Json], dict[str, Json]]


class Opened(NamedTuple):
    saves: Saves
    fields: Fields
    values: dict[str, Json]
    unknown: dict[str, Json]
    known: disk.Snapshot | None
    theirs: Settings
    legacy: list[Mapping[str, Json]]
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


def _theirs(now: Opened, looks: Sequence[disk.Held], /) -> Settings:
    seen = now.known
    theirs: Settings = now.theirs
    for held in looks:
        if held is None:
            theirs = {}, {}
        elif isinstance(held, disk.Unreadable) or held == seen:
            continue
        elif isinstance(held, disk.Fallback) and theirs is not now.theirs:
            continue
        else:
            with suppress(ValueError):
                extra = disk.versioned(json.loads(held[0].decode()), VERSION, SHAPE)
                if isinstance(extra, dict):
                    theirs = cast(dict[str, Json], extra.pop("values")), extra
        seen = held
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
    data = disk.read(path)
    if not isinstance(data, disk.Unreadable | None):
        data = disk.versioned(data, VERSION, SHAPE)
    match data:
        case disk.Unreadable(reason):
            notes.append(
                f"{LIBRARY}/{NAME} is blocked ({reason}):"
                " none of its settings come in this run, and none is saved"
            )
            values, unknown, blocked = {}, {}, reason
        case {"version": _, "values": dict(values), **unknown}:
            blocked = None
        case _:
            values, unknown, blocked = {}, {}, None
    for name, value in {**old_pedal, **choices, **values}.items():
        if name not in fields:
            notes.append(f"setting {name}: no slice has this field. {LEFT_OUT}")
            continue
        try:
            state = _set(state, fields, name, value)
        except ValueError as error:
            notes.append(f"setting {error} {LEFT_OUT}")
    saves = Saves(path, values.copy())
    old: list[Mapping[str, Json]] = [old_pedal, choices]
    memory[:] = [Opened(saves, fields, values, unknown, None, ({}, {}), old, blocked)]
    return state, tuple(notes)


def _unsaved(now: Opened) -> bool:
    folder = now.saves.path.parent.parent
    for index, data in enumerate((_old_pedal(folder), _choices(folder))):
        if isinstance(data, dict):
            now.legacy[index] = data

    def effective(values: dict[str, Json], name: str) -> object:
        kind, at = now.fields[name]
        fit = decode(kind, {at: values[name]}) if name in values else kind()
        return getattr(kind() if isinstance(fit, Rejected) else fit, at)

    saved = {**now.legacy[0], **now.legacy[1], **cast(dict[str, Json], now.saves.kept)}
    names = (name for name in now.values if name in now.fields)
    return any(effective(saved, n) != effective(now.values, n) for n in names)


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
    path, read, old = now.saves.path, disk.contents, now.known
    held, sent = [read(path, old)], list[disk.Snapshot]()
    theirs = _theirs(now, held)
    values, unknown = {**theirs[0], **now.values}, {**theirs[1], **now.unknown}
    data: Json = {**unknown, "version": VERSION, "values": values}
    try:
        disk.write(path, data, lambda s: (sent.append(s), held.append(read(path, old))))
    except OSError:
        seen = _theirs(now, [h for h in held if not isinstance(h, disk.Fallback)])
        if seen is not now.theirs:
            now.saves.kept = seen[0]
            sources = now.theirs, _theirs(now._replace(known=None), [old])
            kept, extra = (
                dict(p for p in d.items() if any(p in s[i].items() for s in sources))
                for i, d in enumerate(seen)
            )
            memory[0] = now._replace(known=None, theirs=(kept, extra))
        now.saves.turn(_unsaved(now), emit)
        raise
    now.saves.kept = values
    memory[0] = now._replace(known=sent[-1], theirs=_theirs(now, held))
    now.saves.turn(False, emit)
