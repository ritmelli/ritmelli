from dataclasses import replace

from ritmelli.audio.effects import FileReleased
from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.on_audio_found import audio_found
from ritmelli.features.library.on_file_released import file_released
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.ops.let_go import Located
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.library.tuning import KEPT_AFTER_DELETE
from ritmelli.features.playback.state import PlaybackState, QuickSound, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.storage.effects import AudioFound, DeleteAudio, FindAudio, SaveShelf
from ritmelli.testing import run

ONE = Record("r1", "One", 200.0, "aaaaaaaaaaa", None, None, "2000-01-01T00:00:00")
TWO = Record("r2", "Two", 10.0, None, None, None, "2000-01-01T00:00:00")
THREE = Record("r3", "Three", 300.0, None, None, None, "2000-01-01T00:00:00")
LIBRARY = LibraryState(shelf=(ONE, TWO, THREE))
DECK = PlaybackState(
    Track("shelf:r1", "One"), "playing", on_top=(QuickSound("shelf:r2", "Two", 0),)
)
FIRST = Entry("q1", "shelf:r3", "Three")
SECOND = Entry("q2", "shelf:r1", "One")
QUEUE = QueueState(
    items=(FIRST, SECOND),
    shuffle=True,
    built_order=("q2", "q1"),
    history=(Track("shelf:r1", "One"), Track("shelf:r3", "Three")),
)
START = State().put(LIBRARY).put(DECK).put(QUEUE)
WAIT = Wait(KEPT_AFTER_DELETE, lane="library.removed:r1")


def test_only_the_deck_marks_the_video_of_the_deleted_record_as_played() -> None:
    idle = START.put(PlaybackState())
    shelf = (TWO, THREE)
    left = replace(
        QUEUE,
        items=(FIRST,),
        built_order=("q1",),
        history=(Track("shelf:r3", "Three"),),
    )
    played = replace(left, played=("youtube:aaaaaaaaaaa",))
    gone = Located(ONE, (), looking=1)
    library = LibraryState(shelf=shelf, removed=(gone,))
    assert run(START, Delete("r1")) == Outcome(
        START.put(replace(library, removed=(replace(gone, releases=()),))).put(played),
        effects=(FindAudio("r1"), SaveShelf(shelf), WAIT),
        events=(TempoAsked(),),
    )
    assert run(idle, Delete("r1")) == Outcome(
        idle.put(library).put(left),
        effects=(FindAudio("r1"), SaveShelf(shelf), WAIT),
        events=(TempoAsked(),),
    )


def test_a_record_on_top_waits_for_the_sound_and_each_keeps_its_place() -> None:
    left = replace(
        QUEUE, items=(SECOND,), built_order=("q2",), history=(Track("shelf:r1", "One"),)
    )
    long = replace(TWO, duration=120.0)
    start = START.put(LibraryState((ONE, long, THREE)))
    found = AudioFound(FindAudio("r2"), "library/r2.webm")
    gone = audio_found(run(start, Delete("r2")).state, found).state
    pending = Located(long, ("r1",), (found.stream,), releases=())
    assert gone[LibraryState].removed == (pending,)
    due = Waited(replace(WAIT, lane="library.removed:r2"), "now")
    assert waited(gone, due).effects == (due.of,)
    quiet = file_released(gone.put(PlaybackState()), FileReleased(found.stream))
    deleted = DeleteAudio("r2", False, lane=due.of.lane)
    assert waited(quiet.state, due).effects[0] == deleted
    third = replace(WAIT, lane="library.removed:r3")
    last = Located(THREE, ("r1", "r2"), looking=1)
    off_both = LibraryState((ONE, TWO), removed=(last,))
    assert run(START, Delete("r3")) == Outcome(
        START.put(off_both).put(left),
        effects=(FindAudio("r3"), SaveShelf((ONE, TWO)), third),
        events=(NextChanged(), TempoAsked()),
    )


def test_a_record_off_the_shelf_or_a_shelf_file_that_did_not_open_refuses() -> None:
    closing = START.put(WindowState(closing=True))
    assert run(closing, Delete("r1")).rejected == Rejected("delete.closing")
    blocked = START.put(replace(LIBRARY, unread=("library/shelf.json",)))
    assert run(START, Delete("r4")) == Outcome(
        START, rejected=Rejected("library.missing")
    )
    assert run(blocked, Delete("r1")) == Outcome(
        blocked, rejected=Rejected("library.read_only")
    )
