from ritmelli.features.library.ops.rows_to_keep import rows_to_keep
from ritmelli.features.library.state import LibraryState, VideoLoudness
from ritmelli.kernel import State


def loudness_for(state: State, ref: str, lufs: float, /) -> tuple[VideoLoudness, ...]:
    library, now = state[LibraryState], VideoLoudness(ref, round(lufs, 1))
    shelf = library.shelf
    not_leveled = {f"youtube:{each.youtube_id}" for each in shelf if each.lufs is None}
    return rows_to_keep(state, library.loudness, now, not_leveled)
