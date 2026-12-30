import ntpath

from ritmelli.audio.effects import FileReleased
from ritmelli.features.library.ops.undo_over import file_waits
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.storage.effects import AudioReleased


@on(FileReleased)
def file_released(state: State, event: FileReleased, /) -> Outcome[Result]:
    """A download names the file by the id of its record. The file of a removed record
    stays for its undo, whoever lets go of it."""
    record = ntpath.splitext(ntpath.basename(event.stream))[0]
    if file_waits(state, record):
        return Outcome(state)
    return Outcome(state, effects=(AudioReleased(event.stream),))
