from dataclasses import asdict, replace
from pathlib import Path

from ritmelli.features.autoplay.ops.take_tempos import take_tempos
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Emit, State, runs
from ritmelli.storage import disk
from ritmelli.storage.album_tracks.run import memory, read_new, read_old
from ritmelli.storage.effects import SaveTempos
from ritmelli.storage.legacy import tempos as legacy
from ritmelli.storage.legacy.folder import LIBRARY

NAME = "tempos.json"
VERSION = 1


def opened(folder: Path, state: State, /) -> tuple[State, tuple[str, ...]]:
    here = folder / LIBRARY
    notes: list[str] = []
    old = legacy.analyzed(read_old(here / legacy.NAME, "tempos", notes))
    new, blocked = read_new(
        here / NAME, VERSION, AutoplayState, "analyzed", "tempos", notes
    )
    named = {each.ref for each in new.analyzed}
    found = (*(each for each in old if each.ref not in named), *new.analyzed)
    memory[NAME] = (here / NAME, blocked)
    autoplay = replace(state[AutoplayState], analyzed=found)
    library = state[LibraryState]
    measured = replace(library, shelf=take_tempos(library.shelf, autoplay.analyzed))
    return state.put(autoplay).put(measured), tuple(notes)


@runs(SaveTempos, rail="storage")
def save_tempos(effect: SaveTempos, _emit: Emit, /) -> None:
    path, blocked = memory[NAME]
    if blocked:
        raise RuntimeError(blocked)
    disk.write(
        path,
        {"version": VERSION, "analyzed": [asdict(each) for each in effect.analyzed]},
    )
