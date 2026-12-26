from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import State


def left_to_file(state: State, ref: str, /) -> bool:
    return any(job.id == ref and job.play for job in state[LibraryState].downloads)
