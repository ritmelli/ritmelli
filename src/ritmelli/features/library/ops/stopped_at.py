from dataclasses import replace

from ritmelli.features.library.ops.played import played
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import State
from ritmelli.storage.effects import SaveShelf


def stopped_at(
    state: State, ref: str, seconds: float, /
) -> tuple[State, tuple[SaveShelf, ...]]:
    library, kept = state[LibraryState], round(seconds, 1)
    record = played(state, ref)
    fetched = {each.record_id for each in library.downloads if each.id == ref}
    shelf = tuple(
        replace(each, last_position=kept)
        if each is record or each.id in fetched
        else each
        for each in library.shelf
    )
    if shelf == library.shelf:
        return state, ()
    return state.put(replace(library, shelf=shelf)), (SaveShelf(shelf),)
