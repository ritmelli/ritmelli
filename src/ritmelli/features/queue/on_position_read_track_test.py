from dataclasses import replace

from ritmelli.audio.effects import PositionRead, ReadPosition
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_position_read import position_read
from ritmelli.features.queue.ops.went_back import WentBack
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.storage.effects import SaveShelf

ONE = Track("mock:one", "One")
TWO = Record("r2", "Two", 200.0, None, None, None, "")
PLAYING = (
    State()
    .put(LibraryState(shelf=(TWO,)))
    .put(PlaybackState(Track("shelf:r2", "Two"), "playing"))
)
READ = PositionRead(ReadPosition("track:shelf:r2"), 42.0)


def test_previous_track_goes_back_past_3_s_and_saves_the_position() -> None:
    done = position_read(PLAYING.put(QueueState(history=(ONE,))), READ)
    assert done.result == WentBack("previous")
    assert done.state[PlaybackState].track == ONE
    saved = (replace(TWO, last_position=42.0),)
    assert done.state[LibraryState].shelf == saved
    assert done.effects[0] == SaveShelf(saved)


def test_previous_track_refuses_if_history_emptied_during_the_read() -> None:
    assert position_read(PLAYING, READ) == Outcome(
        PLAYING, rejected=Rejected("queue.no_previous")
    )
