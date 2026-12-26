from dataclasses import replace

from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.storage.effects import SaveTurned


@on(SaveTurned)
def save_turned(state: State, event: SaveTurned, /) -> Outcome[Result]:
    library = state[LibraryState]
    others = tuple(file for file in library.unsaved if file != event.file)
    unsaved = (*others, event.file) if event.failing else others
    return Outcome(state.put(replace(library, unsaved=unsaved)))
