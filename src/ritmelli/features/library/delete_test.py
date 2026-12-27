from dataclasses import replace

from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.state import LibraryState, Record, Removed
from ritmelli.features.playback.state import PlaybackState, QuickSound, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.ports.clock.effects import Wait, Waited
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
AT = "2026-01-01T00:00:00+00:00"


def held(record: str) -> Wait:
    return Wait(60.0, lane=f"library.removed:{record}")


def test_the_deck_keeps_the_video_of_its_record_as_played_and_an_empty_one_no() -> None:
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
    assert run(START, Delete("r1")) == Outcome(
        START.put(library).put(played),
        effects=(SaveShelf(shelf), held("r1")),
        events=(TempoAsked(),),
    )
    assert run(idle, Delete("r1")) == Outcome(
        idle.put(library).put(left),
        effects=(SaveShelf(shelf), held("r1")),
        events=(TempoAsked(),),
    )


def test_a_record_on_top_waits_for_the_sound_and_each_keeps_its_place() -> None:
    left = replace(
        QUEUE, items=(SECOND,), built_order=("q2",), history=(Track("shelf:r1", "One"),)
    )
    on_top = LibraryState(shelf=(ONE, THREE), removed=(Removed(TWO, ("r1",)),))
    off_both = LibraryState(shelf=(ONE, TWO), removed=(Removed(THREE, ("r1", "r2")),))
    second = run(START, Delete("r2"))
    assert second == Outcome(
        START.put(on_top),
        effects=(SaveShelf((ONE, THREE)), held("r2")),
        events=(TempoAsked(),),
    )
    assert run(START, Delete("r3")) == Outcome(
        START.put(off_both).put(left),
        effects=(SaveShelf((ONE, TWO)), held("r3")),
        events=(NextChanged(), TempoAsked()),
    )
    again = replace(LIBRARY, removed=(Removed(replace(TWO, title="Old"), ()),))
    assert run(START.put(again), Delete("r2")).state == second.state
    ended = waited(second.state, Waited(held("r2"), AT))
    assert ended.effects == (held("r2"),)
    saved = replace(ended.state[LibraryState], shelf=LIBRARY.shelf)
    assert run(START.put(saved), Delete("r2")) == second


def test_a_record_off_the_shelf_or_a_shelf_file_that_did_not_open_refuses() -> None:
    closing = START.put(WindowState(closing=True))
    refused = Rejected("delete.closing")
    assert run(closing, Delete("r1")) == Outcome(closing, rejected=refused)
    blocked = START.put(replace(LIBRARY, unread=("library/shelf.json",)))
    assert run(START, Delete("r4")) == Outcome(
        START, rejected=Rejected("library.missing")
    )
    assert run(blocked, Delete("r1")) == Outcome(
        blocked, rejected=Rejected("library.read_only")
    )
