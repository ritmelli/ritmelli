from pathlib import Path
from typing import NamedTuple

from ritmelli import diagnostics
from ritmelli.features.library.state import LibraryState
from ritmelli.health.rule import Look, Wrong, rule
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.legacy.folder import LIBRARY, NEW, OLD
from ritmelli.storage.shelf import file, run

SHELF = f"{LIBRARY}/{run.NAME}"


class Kept(NamedTuple):
    """What the two shelf files of a data folder hold, also what the app refuses to
    show. A record counts by its id, and one of the new file with no text id by its
    place. `imported` also has the ids of the records deleted since."""

    records: set[object]
    imported: tuple[Json, ...]
    unread: set[str]


def kept(data_folder: Path, /) -> Kept:
    here, unread = data_folder / LIBRARY, set[str]()
    new: dict[str, Json] | None = None
    old: list[dict[str, Json]] = []
    match disk.read(here / run.NAME):
        case None:
            pass
        case {"records": list(rows), "imported": list(ids)}:
            texts: list[Json] = [each for each in ids if isinstance(each, str)]
            new = {"records": rows, "imported": texts}
        case _:
            unread.add(SHELF)
    match disk.read(here / run.OLD):
        case None:
            pass
        case list(rows):
            fit = (row for row in rows if isinstance(row, dict))
            old = [row for row in fit if isinstance(row.get("id"), str)]
        case _:
            unread.add(f"{LIBRARY}/{run.OLD}")
    shelf = file.opened(new, old)
    records = set[object](row["id"] for row in shelf.records)
    records.update(range(len(shelf.aside)))
    return Kept(records, shelf.imported, unread)


@rule("library.shelf_gone", after=0.0)
def shelf_gone(now: Look, before: Look, /) -> Wrong | None:
    """The first look has itself as the look before. Only that one reads the files.
    Only `shelf.json` says which records of the old file were deleted. When it opened
    for the app and is held now, no record counts as missing."""
    if now is not before:
        return None
    library, old_folder = now.state[LibraryState], now.data_folder.name == OLD
    here = kept(now.data_folder)
    other = kept(now.data_folder.with_name(NEW if old_folder else OLD))
    shown = {each.id for each in library.shelf}
    held = SHELF in here.unread - {*library.unread}
    missing = set[object]() if held else here.records - shown
    fields = {
        "shown": len(shown),
        "here": len(here.records),
        "other": len(other.records),
        "missing": len(missing),
        "unread": len({*library.unread, *here.unread}) + len(other.unread),
        "old_folder": old_folder,
    }
    diagnostics.reason("library.opened", **fields)
    none_here = not (shown or here.imported or here.unread)
    elsewhere = none_here and (other.records or other.unread)
    gone = missing or library.unread or elsewhere
    return Wrong(None, fields) if gone else None
