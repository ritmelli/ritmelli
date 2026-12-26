from ritmelli.features.library.state import LibraryState, Record
from ritmelli.kernel import State


def refs_of(state: State, record: Record, /) -> set[str]:
    downloads = state[LibraryState].downloads
    brought = {each.id for each in downloads if each.record_id == record.id}
    return {f"shelf:{record.id}", f"youtube:{record.youtube_id}", *brought}


def same_refs(state: State, ref: str, /) -> set[str]:
    shelf = state[LibraryState].shelf
    named = (refs_of(state, each) for each in shelf if f"shelf:{each.id}" == ref)
    return next(named, {ref})
