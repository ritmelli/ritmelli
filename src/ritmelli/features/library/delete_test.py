from dataclasses import replace

from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.ops.undo_over import undo_wait
from ritmelli.features.library.state import LibraryState, Record, Removed
from ritmelli.features.playback.state import PlaybackState, QuickSound, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.storage.effects import SaveShelf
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


def test_a_record_can_come_back_and_on_the_deck_its_video_counts_as_played() -> None:
    idle = START.put(PlaybackState())
    shelf = (TWO, THREE)
    left = replace(
        QUEUE,
        items=(FIRST,),
        built_order=("q1",),
        history=(Track("shelf:r3", "Three"),),
    )
    played = replace(left, played=("youtube:aaaaaaaaaaa",))
    assert run(START, Delete("r1")) == Outcome(
        START.put(LibraryState(shelf, removed=(Removed(ONE, ()),))).put(played),
        effects=(SaveShelf(shelf), undo_wait("r1")),
        events=(TempoAsked(),),
    )
    assert run(idle, Delete("r1")) == Outcome(
        idle.put(LibraryState(shelf, removed=(Removed(ONE, ()),))).put(left),
        effects=(SaveShelf(shelf), undo_wait("r1")),
        events=(TempoAsked(),),
    )


def test_a_record_off_the_deck_keeps_the_ones_before_it_for_its_place() -> None:
    left = replace(
        QUEUE, items=(SECOND,), built_order=("q2",), history=(Track("shelf:r1", "One"),)
    )
    gone = (Removed(THREE, ("r1", "r2")),)
    assert run(START, Delete("r2")) == Outcome(
        START.put(LibraryState((ONE, THREE), removed=(Removed(TWO, ("r1",)),))),
        effects=(SaveShelf((ONE, THREE)), undo_wait("r2")),
        events=(TempoAsked(),),
    )
    assert run(START, Delete("r3")) == Outcome(
        START.put(LibraryState((ONE, TWO), removed=gone)).put(left),
        effects=(SaveShelf((ONE, TWO)), undo_wait("r3")),
        events=(NextChanged(), TempoAsked()),
    )


def test_a_record_off_the_shelf_or_a_shelf_file_that_did_not_open_refuses() -> None:
    blocked = START.put(replace(LIBRARY, unread=("library/shelf.json",)))
    assert run(START, Delete("r4")) == Outcome(
        START, rejected=Rejected("library.missing")
    )
    assert run(blocked, Delete("r1")) == Outcome(
        blocked, rejected=Rejected("library.read_only")
    )
