from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import State


def link_of(state: State, ref: str, /) -> str | None:
    shelf = state[LibraryState].shelf
    link = next((each.link for each in shelf if f"shelf:{each.id}" == ref), None)
    return f"youtube:{link}" if link else None


def can_stream(state: State, ref: str, /) -> bool:
    return ref.startswith("youtube:") or link_of(state, ref) is not None
