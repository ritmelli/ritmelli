from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from typing import cast

from ritmelli.kernel.codec import Json, decode

VERSION = 1
KNOWN = ("version", "records", "imported", "waiting")


@dataclass(frozen=True)
class Waiting:
    """The audio file of a deleted record, still in the folder. Another file that took
    its name since has another size or another time, and is not it."""

    file: str
    size: int
    modified: int


@dataclass(frozen=True)
class Shelf:
    records: tuple[Mapping[str, Json], ...]
    imported: tuple[Json, ...]
    unknown: dict[str, Json]
    aside: tuple[Json, ...]
    blocked: str | None
    waiting: tuple[Waiting, ...] = ()


def _waiting(rows: Json, /) -> tuple[Waiting, ...]:
    given = rows if isinstance(rows, list) else []
    read = [decode(Waiting, row) for row in given if isinstance(row, dict)]
    return tuple(each for each in read if isinstance(each, Waiting))


def opened(
    new: Mapping[str, Json] | None, old: Sequence[Mapping[str, Json]] | None, /
) -> Shelf:
    match new:
        case {"records": list(rows), "imported": list(imported)}:
            unknown = {key: value for key, value in new.items() if key not in KNOWN}
            waiting = _waiting(new.get("waiting"))
        case _:
            rows, imported, unknown, waiting = [], [], {}, ()
    records: list[Mapping[str, Json]] = []
    aside: list[Json] = []
    taken = set(imported)
    for row in rows:
        match row:
            case {"id": str(record_id)}:
                records.append(row)
                taken.add(record_id)
            case _:
                aside.append(row)
    entered: list[Json] = []
    listed = set(imported)
    for row in old or ():
        if row["id"] not in taken:
            taken.add(row["id"])
            records.append(row)
        if row["id"] not in listed:
            listed.add(row["id"])
            entered.append(row["id"])
    known = (*imported, *entered)
    return Shelf(tuple(records), known, unknown, tuple(aside), None, waiting)


def blocked(old: Sequence[Mapping[str, Json]] | None, reason: str, /) -> Shelf:
    return replace(opened(None, old), blocked=reason)


def written(
    shelf: Shelf, records: Sequence[Mapping[str, Json]], files: Mapping[str, str], /
) -> tuple[Shelf, dict[str, Json]]:
    audio = {record_id: {"file": name} for record_id, name in files.items()}
    before = audio | {row["id"]: row for row in shelf.records}
    rows = tuple({**before.get(fields["id"], {}), **fields} for fields in records)
    after = replace(shelf, records=rows)
    return after, data(after)


def data(shelf: Shelf, /) -> dict[str, Json]:
    waiting: list[Json] = [asdict(each) for each in shelf.waiting]
    records = cast(tuple[dict[str, Json], ...], shelf.records)
    return {
        "version": VERSION,
        "records": [*records, *shelf.aside],
        "imported": list(shelf.imported),
        **({"waiting": waiting} if waiting else {}),
        **shelf.unknown,
    }
