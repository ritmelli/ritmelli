from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import State


def link_of(state: State, ref: str, /) -> str | None:
    shelf = state[LibraryState].shelf
    link = next((each.link for each in shelf if f"shelf:{each.id}" == ref), None)
    return f"youtube:{link}" if link else None
