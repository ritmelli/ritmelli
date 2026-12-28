from dataclasses import replace

from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.ops.let_go import Located
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, QuickSound, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.storage.effects import FindAudio, SaveShelf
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
WAIT = Wait(60.0, lane="library.removed:r1")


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
    library = LibraryState(shelf=shelf, removed=(Located(ONE, ()),))
    assert run(START, Delete("r1")) == Outcome(
        START.put(library).put(played),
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
    again = START.put(replace(LIBRARY, removed=(Located(TWO, (), "r2.webm"),)))
    on_top = LibraryState((ONE, THREE), removed=(Located(TWO, ("r1",), "r2.webm"),))
    off_both = LibraryState(shelf=(ONE, TWO), removed=(Located(THREE, ("r1", "r2")),))
    second = replace(WAIT, lane="library.removed:r2")
    third = replace(WAIT, lane="library.removed:r3")
    assert run(again, Delete("r2")) == Outcome(
        START.put(on_top),
        effects=(FindAudio("r2"), SaveShelf((ONE, THREE)), second),
        events=(TempoAsked(),),
    )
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
