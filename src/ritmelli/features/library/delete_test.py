from dataclasses import replace

from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.library.tuning import UNDO
from ritmelli.features.playback.state import PlaybackState, QuickSound, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.ports.clock.effects import Wait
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


def undo(record: str) -> Wait:
    return Wait(UNDO, lane=f"library.deleted:{record}")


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
        effects=(SaveShelf(shelf), undo("r1"), DeleteAudio("r1", in_use=True)),
        events=(TempoAsked(),),
    )
    assert run(idle, Delete("r1")) == Outcome(
        idle.put(LibraryState(shelf=shelf)).put(left),
        effects=(SaveShelf(shelf), undo("r1"), DeleteAudio("r1", in_use=False)),
        events=(TempoAsked(),),
    )


def test_a_record_on_top_waits_for_the_sound_and_one_off_both_does_not() -> None:
    left = replace(
        QUEUE, items=(SECOND,), built_order=("q2",), history=(Track("shelf:r1", "One"),)
    )
    assert run(START, Delete("r2")) == Outcome(
        START.put(LibraryState(shelf=(ONE, THREE))),
        effects=(SaveShelf((ONE, THREE)), undo("r2"), DeleteAudio("r2", True)),
        events=(TempoAsked(),),
    )
    assert run(START, Delete("r3")) == Outcome(
        START.put(LibraryState(shelf=(ONE, TWO))).put(left),
        effects=(SaveShelf((ONE, TWO)), undo("r3"), DeleteAudio("r3", False)),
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
