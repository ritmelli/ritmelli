from dataclasses import replace

from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.state import LibraryState, Record, Removed
from ritmelli.features.playback.state import PlaybackState, QuickSound, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Effect, Outcome, Rejected, State
from ritmelli.ports.clock.effects import Wait, Waited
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
AT = "2026-01-01T00:00:00+00:00"


def held(record: str) -> Wait:
    return Wait(60.0, lane=f"library.removed:{record}")


def _file_goes(left: State, record: str) -> tuple[Effect, ...]:
    return waited(left, Waited(held(record), AT)).effects[1:]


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
    library = LibraryState(shelf=shelf, removed=(Removed(ONE, ()),))
    on_deck, off_deck = run(START, Delete("r1")), run(idle, Delete("r1"))
    assert on_deck == Outcome(
        START.put(library).put(played),
        effects=(SaveShelf(shelf, waiting=("r1",)), held("r1")),
        events=(TempoAsked(),),
    )
    assert off_deck == Outcome(
        idle.put(library).put(left),
        effects=(SaveShelf(shelf, waiting=("r1",)), held("r1")),
        events=(TempoAsked(),),
    )
    assert _file_goes(on_deck.state, "r1") == (DeleteAudio("r1", in_use=True),)
    assert _file_goes(off_deck.state, "r1") == (DeleteAudio("r1", in_use=False),)


def test_a_record_on_top_waits_for_the_sound_and_one_off_both_goes_at_once() -> None:
    left = replace(
        QUEUE, items=(SECOND,), built_order=("q2",), history=(Track("shelf:r1", "One"),)
    )
    on_top = LibraryState(shelf=(ONE, THREE), removed=(Removed(TWO, ("r1",)),))
    off_both = LibraryState(shelf=(ONE, TWO), removed=(Removed(THREE, ("r1", "r2")),))
    second, third = run(START, Delete("r2")), run(START, Delete("r3"))
    assert second == Outcome(
        START.put(on_top),
        effects=(SaveShelf((ONE, THREE), waiting=("r2",)), held("r2")),
        events=(TempoAsked(),),
    )
    assert third == Outcome(
        START.put(off_both).put(left),
        effects=(SaveShelf((ONE, TWO), waiting=("r3",)), held("r3")),
        events=(NextChanged(), TempoAsked()),
    )
    again = replace(LIBRARY, removed=(Removed(replace(TWO, title="Old"), ()),))
    assert run(START.put(again), Delete("r2")).state == second.state
    assert _file_goes(second.state, "r2") == (DeleteAudio("r2", in_use=True),)
    assert _file_goes(third.state, "r3") == (DeleteAudio("r3", in_use=False),)


def test_a_record_off_the_shelf_or_a_shelf_file_that_did_not_open_refuses() -> None:
    blocked = START.put(replace(LIBRARY, unread=("library/shelf.json",)))
    assert run(START, Delete("r4")) == Outcome(
        START, rejected=Rejected("library.missing")
    )
    assert run(blocked, Delete("r1")) == Outcome(
        blocked, rejected=Rejected("library.read_only")
    )
