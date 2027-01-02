from dataclasses import replace

from ritmelli.audio.effects import ReadPosition
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.state import LibraryState, Record, Removed
from ritmelli.features.playback.ops.stopped_test import STOP
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.window.shutdown import Shutdown
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.window.effects import CloseWindow
from ritmelli.storage.effects import DeleteAudio
from ritmelli.testing import run

SILENT = State().put(PlaybackState()).put(AutoplayState()).put(LibraryState())
LAST = (*STOP, CloseWindow())


def test_with_no_second_to_read_the_sound_stops_and_then_the_window_closes() -> None:
    window, one = WindowState(welcome_seen=True), Track("shelf:r1", "One")
    closed = SILENT.put(replace(window, closing=True))
    assert run(window, Shutdown()) == Outcome(closed, effects=LAST)
    ended = State().put(window).put(PlaybackState(one, "ended"))
    assert run(ended, Shutdown()) == Outcome(closed, effects=LAST)
    loading = State().put(window).put(PlaybackState(one, "loading", starting=True))
    assert run(loading, Shutdown()) == Outcome(closed, effects=LAST)


def test_a_record_that_plays_has_its_second_read_before_the_window_closes() -> None:
    deck = PlaybackState(Track("shelf:r1", "One"), "playing")
    assert run(State().put(deck), Shutdown()) == Outcome(
        State().put(deck).put(LibraryState()).put(WindowState(closing=True)),
        reply_on=ReadPosition("shelf:r1"),
    )


def test_the_file_of_a_removed_record_goes_at_once_unless_the_sound_holds_it() -> None:
    record = Record("r1", "One", None, None, None, None, "2000")
    start = State().put(LibraryState(removed=(Removed(record, ()),)))
    held = DeleteAudio("r1", in_use=True)
    closed = run(start, Shutdown())
    assert closed.effects == (held, DeleteAudio("r1", in_use=False), *LAST)
    assert closed.state[LibraryState] == LibraryState()
    playing = PlaybackState(Track("shelf:r1", "One"), "playing")
    assert run(start.put(playing), Shutdown()).effects == (held,)
