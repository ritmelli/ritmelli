from dataclasses import replace

from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, QuickSound, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.storage.effects import DeleteAudio, SaveShelf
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


def test_the_deck_holds_the_file_of_its_record_and_an_empty_deck_does_not() -> None:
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
        START.put(LibraryState(shelf=shelf)).put(played),
        effects=(SaveShelf(shelf, deleted=("r1",)), DeleteAudio("r1", in_use=True)),
        events=(TempoAsked(),),
    )
    assert run(idle, Delete("r1")) == Outcome(
        idle.put(LibraryState(shelf=shelf)).put(left),
        effects=(SaveShelf(shelf, deleted=("r1",)), DeleteAudio("r1", in_use=False)),
        events=(TempoAsked(),),
    )


def test_a_record_on_top_waits_for_the_sound_and_one_off_both_goes_at_once() -> None:
    left = replace(
        QUEUE, items=(SECOND,), built_order=("q2",), history=(Track("shelf:r1", "One"),)
    )
    on_top = SaveShelf((ONE, THREE), deleted=("r2",))
    off_both = SaveShelf((ONE, TWO), deleted=("r3",))
    assert run(START, Delete("r2")) == Outcome(
        START.put(LibraryState(shelf=(ONE, THREE))),
        effects=(on_top, DeleteAudio("r2", in_use=True)),
        events=(TempoAsked(),),
    )
    assert run(START, Delete("r3")) == Outcome(
        START.put(LibraryState(shelf=(ONE, TWO))).put(left),
        effects=(off_both, DeleteAudio("r3", in_use=False)),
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
