import os
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import replace
from functools import cache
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
    known: disk.Content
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


def _link(
    path: Path, content: disk.Content, contents: Callable[[Path], disk.Content], /
) -> list[tuple[Path, bytes]]:
    """Gives the file at path one more name, unless a copy is that file already or has
    its content. A link needs neither a read nor room on the disk. On a disk with no
    links, this gives the copy that is left to write."""
    n = 1
    while (beside := path.with_name(f"{path.stem}.unopened-{n}{path.suffix}")).exists():
        if beside.samefile(path):
            return []
        if isinstance(content, bytes) and contents(beside) == content:
            return []
        n += 1
    try:
        os.link(path, beside)
    except OSError:
        return [(beside, content)] if isinstance(content, bytes) else []
    return []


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
    known = disk.contents(path)
    values, unknown, blocked = _read(known)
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
    memory[:] = [Opened(saves, fields, first, values, unknown, known, blocked)]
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
    if now.blocked is not None:
        raise RuntimeError(
            f"{LIBRARY}/{NAME} is blocked in this run ({now.blocked}):"
            " no setting is saved"
        )
    now.values[effect.name] = effect.value
    chosen = _taken(now.fields, now.values)
    written: dict[str, Json] = {}
    seen = ""
    path, content, data = now.saves.path, now.known, b""
    left: list[tuple[Path, bytes]] = []
    read_once = cache(disk.contents)

    def merged() -> bytes:
        nonlocal content, data, seen, written
        content = disk.contents(path)
        found, _, unread = _read(content)
        if unread is None and (text := repr(found)) != seen:
            seen, now.saves.kept = text, now.first | _taken(now.fields, found)
        written = {**found, **now.values}
        data = disk.encoded({"version": VERSION, "values": written, **now.unknown})
        return data

    def keep() -> None:
        """While another program holds the file, its swap with itself is refused, so a
        save that waits for it makes no copy."""
        left.clear()
        if content != now.known:
            with suppress(FileNotFoundError):
                os.replace(path, path)
                left.extend(_link(path, content, read_once))

    now.saves.write(merged, lambda: now.saves.kept | chosen, emit, keep)
    now.saves.kept = now.first | _taken(now.fields, written)
    memory[0] = now._replace(known=data)
    for copy in left:
        with suppress(OSError):
            disk.write_bytes(*copy)
