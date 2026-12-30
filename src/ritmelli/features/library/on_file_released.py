import ntpath

from ritmelli.audio.effects import FileReleased
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.storage.effects import AudioReleased


@on(FileReleased)
def file_released(state: State, event: FileReleased, /) -> Outcome[Result]:
    """A download names the file by the id of its record. The file of a removed record
    stays for its undo, whoever lets go of it."""
    record = ntpath.splitext(ntpath.basename(event.stream))[0]
    if any(each.record.id == record for each in state[LibraryState].removed):
        return Outcome(state)
    return Outcome(state, effects=(AudioReleased(event.stream),))
