from dataclasses import asdict, fields, replace
from pathlib import Path

from ritmelli.features.pairing.state import PairingState, Phone
from ritmelli.kernel import Emit, State, message, runs
from ritmelli.kernel.codec import Json, decode
from ritmelli.storage import disk
from ritmelli.storage.effects import SavePhones
from ritmelli.storage.legacy import phones as legacy
from ritmelli.storage.legacy.folder import LIBRARY

NAME = "phones.json"
OLD = "celulares.json"
VERSION = 1
FIELDS = {each.name for each in fields(Phone)}

type Row = dict[str, Json]

memory: list[tuple[Path, Row, dict[str, Row], tuple[Json, ...]]] = []


def _old(here: Path, notes: list[str], /) -> list[Row]:
    data = disk.read(here / OLD)
    rows = data if isinstance(data, disk.Unreadable) else legacy.rows(data)
    match data, rows:
        case None, _:
            return []
        case list(), list():
            if left := len(data) - len(rows):
                notes.append(
                    f"{LIBRARY}/{OLD}: left out {left} of {len(data)} items,"
                    " which are not phones"
                )
            return rows
        case _:
            why = (
                rows.reason if isinstance(rows, disk.Unreadable) else "it is not a list"
            )
            notes.append(
                f"{LIBRARY}/{OLD} does not open: {why}. None of its phones come in"
            )
            return []


def _new(data: Json | disk.Unreadable, notes: list[str], /) -> Row:
    if not isinstance(data, disk.Unreadable):
        data = disk.versioned(data, VERSION, {"phones": list})
    if isinstance(data, dict):
        return data
    notes.append(
        f"{LIBRARY}/{NAME} does not open: {data.reason}."
        " No phone starts paired, and the next save writes over it"
    )
    return {}


def _split(
    top: Row, notes: list[str], /
) -> tuple[list[Phone], dict[str, Row], list[Json]]:
    phones: list[Phone] = []
    rows: dict[str, Row] = {}
    aside: list[Json] = []
    items = top.get("phones")
    for n, item in enumerate(items if isinstance(items, list) else (), 1):
        given = item if isinstance(item, dict) else {}
        match decode(Phone, {k: v for k, v in given.items() if k in FIELDS}):
            case Phone() as phone:
                phones.append(phone)
                rows[phone.id] = given
            case refused:
                why = (
                    message("ritmelli.kernel", refused.key, **refused.params).text
                    if isinstance(item, dict)
                    else "It is not a JSON object."
                )
                notes.append(
                    f"{LIBRARY}/{NAME}: item {n} is not shown,"
                    f" and every save keeps it as it is. {why}"
                )
                aside.append(item)
    return phones, rows, aside


def opened(folder: Path, state: State, /) -> tuple[State, tuple[str, ...]]:
    here = folder / LIBRARY
    notes: list[str] = []
    data = disk.read(here / NAME)
    top: Row = {"phones": [*_old(here, notes)]} if data is None else _new(data, notes)
    phones, rows, aside = _split(top, notes)
    memory[:] = [(folder, top, rows, tuple(aside))]
    pairing = replace(state[PairingState], phones=tuple(phones))
    return state.put(pairing), tuple(notes)


@runs(SavePhones, rail="storage")
def save_phones(effect: SavePhones, _emit: Emit, /) -> None:
    if not memory:
        raise RuntimeError("storage is not opened: open the folder before SavePhones")
    [(folder, top, rows, aside)] = memory
    phones = [{**rows.get(each.id, {}), **asdict(each)} for each in effect.phones]
    data: dict[str, Json] = {**top, "version": VERSION, "phones": [*phones, *aside]}
    disk.write(folder / LIBRARY / NAME, data)
