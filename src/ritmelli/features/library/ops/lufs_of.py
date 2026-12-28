from ritmelli.features.library.ops.played import played
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import State


def lufs_of(state: State, ref: str, by_id: str | None = None, /) -> float | None:
    if by_id is not None and (lufs := lufs_of(state, by_id)) is not None:
        return lufs
    record = played(state, ref)
    if record and by_id and by_id != f"youtube:{record.youtube_id}":
        return None
    if record is not None and record.lufs is not None:
        return record.lufs
    video = ref if record is None else f"youtube:{record.youtube_id}"
    kept = state[LibraryState].loudness
    return next((each.lufs for each in kept if each.ref == video), None)
