import os
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import replace
from json import loads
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
LEFT_OUT = "It is left out of the state, and the file keeps it."

type Fields = Mapping[str, tuple[type[Any], str]]
type Settings = tuple[dict[str, Json], dict[str, Json]]


class Opened(NamedTuple):
    saves: Saves
    fields: Fields
    values: dict[str, Json]
    unknown: dict[str, Json]
    theirs: Settings
    legacy: list[Mapping[str, Json]]
    blocked: str | None
    sources: tuple[Settings, ...] = ()
    known: disk.Snapshot | None = None
    retry_size: int | None = None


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


def _theirs(now: Opened, looks: Sequence[disk.Held], /) -> tuple[Settings, int | None]:
    seen, theirs = now.known, now.theirs
    for look in looks:
        if isinstance(held := look, os.stat_result):
            size = held.st_size
            if seen is not now.known or size == now.retry_size:
                continue
            held = disk.stamp(seen[0], held) if seen and size == len(seen[0]) else None
            if held and theirs is not now.theirs:
                continue
        if held is None:
            seen, theirs = None, (dict[str, Json](), dict[str, Json]())
        elif isinstance(held, tuple) and held != seen:
            with suppress(ValueError):
                doc = disk.versioned(loads(held[0].decode()), VERSION, {"values": dict})
                if isinstance(doc, dict):
                    theirs = cast(dict[str, Json], doc.pop("values")), doc
                    seen = seen if isinstance(look, os.stat_result) else held
    return theirs, len(seen[0]) if seen else None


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
        data = disk.versioned(data, VERSION, {"values": dict})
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
    log, old = Saves(path, {**values}), list[Mapping[str, Json]]((old_pedal, choices))
    memory[:] = [Opened(log, fields, values, unknown, ({}, {}), old, blocked)]
    return state, tuple(notes)


def _unsaved(now: Opened) -> bool:
    folder, local = now.saves.path.parent.parent, now.values
    for index, data in enumerate((_old_pedal(folder), _choices(folder))):
        if isinstance(data, dict):
            now.legacy[index] = data

    def value(values: dict[str, Json], name: str) -> object:
        kind, at = now.fields[name]
        fit = decode(kind, {at: values[name]}) if name in values else kind()
        return getattr(kind() if isinstance(fit, Rejected) else fit, at)

    saved = {**now.legacy[0], **now.legacy[1], **cast(dict[str, Json], now.saves.kept)}
    return any(value(saved, n) != value(local, n) for n in local if n in now.fields)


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
    held, sent = [disk.contents(to := now.saves.path)], list[disk.Snapshot]()
    theirs, _ = _theirs(now, held)
    values, unknown = {**theirs[0], **now.values}, {**theirs[1], **now.unknown}
    data: Json = {**unknown, "version": VERSION, "values": values}
    try:
        disk.write(to, data, lambda s: (sent.append(s), held.append(disk.contents(to))))
    except OSError:
        new, size = _theirs(now, [h for h in held if not isinstance(h, os.stat_result)])
        if new is not now.theirs:
            now.saves.kept, sources = new[0], now.sources
            kept, extra = (
                dict(p for p in d.items() if any(p in s[i].items() for s in sources))
                for i, d in enumerate(new)
            )
            memory[0] = now._replace(known=None, retry_size=size, theirs=(kept, extra))
        now.saves.turn(_unsaved(now), emit)
        raise
    now.saves.kept, (due, _) = values, _theirs(now, held)
    both = theirs, due
    memory[0] = now._replace(known=sent[-1], retry_size=None, sources=both, theirs=due)
    now.saves.turn(False, emit)
