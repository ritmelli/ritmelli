from ritmelli.features.library.ops.rows_to_keep import rows_to_keep
from ritmelli.features.library.state import LibraryState, VideoLoudness
from ritmelli.kernel import State


def loudness_for(state: State, ref: str, lufs: float, /) -> tuple[VideoLoudness, ...]:
    others = (each for each in state[LibraryState].loudness if each.ref != ref)
    return rows_to_keep(state, (*others, VideoLoudness(ref, round(lufs, 1))))
