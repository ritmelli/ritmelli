from ritmelli.features.library.state import LibraryState, Record
from ritmelli.kernel import State


def downloaded_id(state: State, ref: str | None, /) -> str | None:
    jobs = state[LibraryState].downloads
    return next((each.record_id for each in jobs if each.id == ref), None)


def played(state: State, ref: str | None, /) -> Record | None:
    shelf = state[LibraryState].shelf
    record = downloaded_id(state, ref)
    return next(
        (
            each
            for each in shelf
            if each.id == record
            or ref in (f"shelf:{each.id}", f"youtube:{each.youtube_id}")
        ),
        None,
    )
