from ntpath import basename

from ritmelli.audio.effects import FileReleased
from ritmelli.features.library.ops.let_go import pending, release
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Outcome, Result, State, on


@on(FileReleased)
def file_released(state: State, event: FileReleased, /) -> Outcome[Result]:
    files = pending(state[LibraryState]).values()
    if any(basename(e.file) == basename(event.stream) for e in files):
        return Outcome(state)
    return Outcome(state, effects=(release(event.stream),))
