from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from ritmelli.kernel import Constant
from ritmelli.kernel.codec import Json, decode

VERSION = 1
KNOWN = ("version", "records", "imported", "downloads", "waiting")
STARTS = Constant(
    3,
    "starts",
    why="A download that did not end is asked for again at this many starts, whatever"
    " the reason. So a video that is gone, or a web radio, does not come back for ever.",
)


@dataclass(frozen=True)
class WaitingFile:
    """A file that a delete left behind. A copy put in its place has another inode."""

    file: str
    size: int
    modified: int
    inode: int


@dataclass(frozen=True)
class Shelf:
    records: tuple[Mapping[str, Json], ...]
    imported: tuple[Json, ...]
    unknown: dict[str, Json]
    aside: tuple[Json, ...]
    blocked: str | None
    downloads: tuple[Mapping[str, Json], ...]
    waiting: tuple[WaitingFile, ...]


def _left(rows: Json, /) -> tuple[Mapping[str, Json], ...]:
    """The downloads that this start asks for again, with this start counted."""
    left: list[Mapping[str, Json]] = []
    for row in rows if isinstance(rows, list) else ():
        match row:
            case {"ref": str(), "label": str(), "starts": int(n)} if n < STARTS:
                left.append({**row, "starts": n + 1})
            case _:
                pass
    return tuple(left)


def _waiting(rows: Json, /) -> tuple[WaitingFile, ...]:
    given = rows if isinstance(rows, list) else []
    read = [decode(WaitingFile, row) for row in given if isinstance(row, dict)]
    return tuple(each for each in read if isinstance(each, WaitingFile))


def opened(
    new: Mapping[str, Json] | None, old: Sequence[Mapping[str, Json]] | None, /
) -> Shelf:
    match new:
        case {"records": list(rows), "imported": list(imported)}:
            unknown = {key: value for key, value in new.items() if key not in KNOWN}
            downloads = _left(new.get("downloads"))
            waiting = _waiting(new.get("waiting"))
        case _:
            rows, imported, unknown, downloads, waiting = [], [], {}, (), ()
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
    ids = (*imported, *entered)
    return Shelf(tuple(records), ids, unknown, tuple(aside), None, downloads, waiting)


def blocked(old: Sequence[Mapping[str, Json]] | None, reason: str, /) -> Shelf:
    return replace(opened(None, old), blocked=reason)


def written(
    shelf: Shelf,
    records: Sequence[Mapping[str, Json]],
    files: Mapping[str, str],
    asked: Sequence[Mapping[str, Json]],
    ended: Sequence[str],
    /,
) -> tuple[Shelf, dict[str, Json]]:
    audio = {record_id: {"file": name} for record_id, name in files.items()}
    before = audio | {row["id"]: row for row in shelf.records}
    rows = tuple({**before.get(fields["id"], {}), **fields} for fields in records)
    left = {row["ref"]: row for row in shelf.downloads}
    left |= {row["ref"]: {**row, "starts": 0} for row in asked}
    downloads = tuple(row for ref, row in left.items() if ref not in ended)
    data: dict[str, Json] = {
        "version": VERSION,
        "records": [*rows, *shelf.aside],
        "imported": list(shelf.imported),
        **({"downloads": [*map(dict, downloads)]} if downloads else {}),
        **shelf.unknown,
    }
    return replace(shelf, records=rows, downloads=downloads), data
