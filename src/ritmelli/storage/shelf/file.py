from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from ritmelli.features.queue.ops.video_id import video_id
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.kernel import Constant
from ritmelli.kernel.codec import Json

VERSION = 1
KNOWN = ("version", "records", "imported", "downloads")
STARTS = Constant(
    3,
    "starts",
    why="A download that did not end is asked for again at this many starts, whatever"
    " the reason. So a video that is gone, or a web radio, does not come back for ever.",
)


@dataclass(frozen=True)
class Shelf:
    records: tuple[Mapping[str, Json], ...]
    imported: tuple[Json, ...]
    unknown: dict[str, Json]
    aside: tuple[Json, ...]
    blocked: str | None
    downloads: tuple[Mapping[str, Json], ...]


def _left(rows: Json, /) -> tuple[Mapping[str, Json], ...]:
    """Keep one pending download per video, including links from older versions."""
    left: dict[str, Mapping[str, Json]] = {}
    for row in rows if isinstance(rows, list) else ():
        match row:
            case {"ref": str(ref), "label": str(), "starts": int(n)} if n < STARTS:
                key = ref_by_video(ref, video_id(ref.partition(":")[2]))
                left[key] = {**row, "ref": key}
            case _:
                pass
    return tuple(left.values())


def opened(
    new: Mapping[str, Json] | None, old: Sequence[Mapping[str, Json]] | None, /
) -> Shelf:
    match new:
        case {"records": list(rows), "imported": list(imported)}:
            unknown = {key: value for key, value in new.items() if key not in KNOWN}
            downloads = _left(new.get("downloads"))
        case _:
            rows, imported, unknown, downloads = [], [], {}, ()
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
    return Shelf(tuple(records), ids, unknown, tuple(aside), None, downloads)


def blocked(old: Sequence[Mapping[str, Json]] | None, reason: str, /) -> Shelf:
    return replace(opened(None, old), blocked=reason)


def counted(shelf: Shelf, /) -> tuple[Shelf, dict[str, Json]]:
    """Each download left with this start counted, and the records as they are."""
    downloads = tuple(
        {**row, "starts": n + 1}
        for row in shelf.downloads
        if isinstance(n := row["starts"], int)
    )
    return written(replace(shelf, downloads=downloads), shelf.records, {}, (), ())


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
