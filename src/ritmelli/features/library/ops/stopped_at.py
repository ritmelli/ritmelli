from dataclasses import replace

from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.ops.same_refs import refs_of
from ritmelli.kernel import State
from ritmelli.storage.effects import SaveShelf


def stopped_at(
    state: State, ref: str, seconds: float, /
) -> tuple[State, tuple[SaveShelf, ...]]:
    library, kept = state[LibraryState], round(seconds, 1)
    shelf = tuple(
        replace(each, last_position=kept) if ref in refs_of(state, each) else each
        for each in library.shelf
    )
    if shelf == library.shelf:
        return state, ()
    return state.put(replace(library, shelf=shelf)), (SaveShelf(shelf),)
