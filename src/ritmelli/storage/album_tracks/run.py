from dataclasses import asdict, replace
from pathlib import Path

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.kernel import Emit, Rejected, State, message, runs
from ritmelli.kernel.codec import Json, decode
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveAlbumTracks
from ritmelli.storage.legacy import album_tracks as legacy
from ritmelli.storage.legacy.folder import LIBRARY

NAME = "album_tracks.json"
VERSION = 1

memory: dict[str, tuple[Path, str | None]] = {}


def read_old(path: Path, what: str, notes: list[str], /) -> dict[str, Json]:
    match disk.read(path):
        case None:
            return {}
        case dict() as data:
            return data
        case disk.Unreadable(reason):
            why = reason
        case _:
            why = "it is not a JSON object"
    notes.append(
        f"{LIBRARY}/{path.name} does not open ({why}): none of its {what}"
        " come in this run, and it is kept as it is"
    )
    return {}


def read_new[T](
    path: Path, version: int, kind: type[T], field: str, what: str, notes: list[str], /
) -> tuple[T, str | None]:
    data = disk.read(path)
    if data is None:
        return kind(), None
    if not isinstance(data, disk.Unreadable):
        data = disk.versioned(data, version, {})
    if isinstance(data, dict):
        found = decode(kind, {field: data.get(field)})
        if not isinstance(found, Rejected):
            return found, None
        said = message("ritmelli.kernel", found.key, **found.params)
        data = disk.Unreadable(said.text)
    blocked = (
        f"{LIBRARY}/{path.name} does not open ({data.reason}): none of its {what}"
        " come in this run, it is kept as it is, and none is saved"
    )
    notes.append(blocked)
    return kind(), blocked


def opened(folder: Path, state: State, /) -> tuple[State, tuple[str, ...]]:
    here = folder / LIBRARY
    notes: list[str] = []
    old = legacy.looked_up(read_old(here / legacy.NAME, "album tracks", notes))
    new, blocked = read_new(
        here / NAME, VERSION, AutoplayState, "looked_up", "album tracks", notes
    )
    named = {each.ref for each in new.looked_up}
    found = (*(each for each in old if each.ref not in named), *new.looked_up)
    memory[NAME] = (here / NAME, blocked)
    autoplay = replace(state[AutoplayState], looked_up=found)
    return state.put(autoplay), tuple(notes)


@runs(SaveAlbumTracks, rail="storage")
def save_album_tracks(effect: SaveAlbumTracks, _emit: Emit, /) -> None:
    path, blocked = memory[NAME]
    if blocked:
        raise RuntimeError(blocked)
    rows: list[Json] = [asdict(each) for each in effect.looked_up]
    disk.write(path, {"version": VERSION, "looked_up": rows})
