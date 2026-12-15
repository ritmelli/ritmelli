from dataclasses import replace

from ritmelli.audio.effects import PositionRead, ReadPosition
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.on_position_read import position_read
from ritmelli.features.queue.on_position_read_test import HISTORY, ONE, R2, SHELF, TWO
from ritmelli.features.queue.ops.went_back import WentBack
from ritmelli.kernel import Outcome, Rejected
from ritmelli.storage.effects import SaveShelf

PLAYING = SHELF.put(PlaybackState(TWO, "playing"))
READ = PositionRead(ReadPosition("track:shelf:r2"), 42.0)


def test_previous_track_goes_back_and_saves_the_position() -> None:
    done = position_read(PLAYING.put(HISTORY), READ)
    assert done.result == WentBack("previous")
    assert done.state[PlaybackState].track == ONE
    saved = (replace(R2, last_position=42.0),)
    assert done.state[LibraryState].shelf == saved
    assert done.effects[0] == SaveShelf(saved)


def test_previous_track_refuses_if_history_emptied_during_the_read() -> None:
    assert position_read(PLAYING, READ) == Outcome(
        PLAYING, rejected=Rejected("queue.no_previous")
    )
