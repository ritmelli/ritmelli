from ritmelli.audio.effects import FileReleased
from ritmelli.features.library.on_file_released import file_released
from ritmelli.features.library.state import LibraryState, Record, Removed
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import AudioReleased


def test_each_file_the_sound_lets_go_of_goes_to_the_storage_with_its_stream() -> None:
    released = FileReleased("library/fixture0001.webm")
    assert file_released(State(), released) == Outcome(
        State(), effects=(AudioReleased("library/fixture0001.webm"),)
    )
    record = Record("fixture0001", "One", None, None, None, None, "2000")
    undo = State().put(LibraryState(removed=(Removed(record, ()),)))
    windows = FileReleased(r"C:\library\fixture0001.webm")
    assert file_released(undo, windows) == Outcome(undo)
    other = FileReleased(r"C:\library\fixture0002.webm")
    assert file_released(undo, other).effects == (AudioReleased(other.stream),)
