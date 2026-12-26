from dataclasses import replace

from ritmelli.features.library.delete import Delete
from ritmelli.features.library.restore import Restore
from ritmelli.features.library.state import LibraryState, Record, Removed
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.spread_tempo_test import EMPTY
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Outcome, Rejected
from ritmelli.storage.effects import SaveShelf
from ritmelli.testing import run

ADDED = "2000-01-01T00:00:00"
ONE = Record("r1", "One", 200.0, None, None, None, ADDED)
VIDEO = Record("r2", "Video", 180.0, "aaaaaaaaaaa", None, None, ADDED)
MINE = replace(VIDEO, title="Mine", album_title="Mine", album_artist="Singer", plays=3)
THREE = Record("r3", "Three", 300.0, None, None, None, ADDED)
FOUR = Record("r4", "Four", 100.0, None, None, None, ADDED)
SHELF = (ONE, MINE, THREE)


def test_two_records_deleted_and_put_back_in_any_order_take_their_places() -> None:
    streamed = PlaybackState(Track("youtube:aaaaaaaaaaa", "Video"), "playing")
    start = EMPTY.put(LibraryState(shelf=(*SHELF, FOUR))).put(streamed)
    down = run(run(start, Delete("r2")).state, Delete("r3")).state
    up = run(run(start, Delete("r3")).state, Delete("r2")).state
    assert run(run(down, Restore("r2")).state, Restore("r3")).state == start
    assert run(run(down, Restore("r3")).state, Restore("r2")).state == start
    assert run(run(up, Restore("r2")).state, Restore("r3")).state == start
    assert run(run(up, Restore("r3")).state, Restore("r2")).state == start


def test_a_record_saved_again_gives_its_place_and_its_name_to_the_one_of_before() -> (
    None
):
    kept = Removed(THREE, ("r1", "r2"))
    library = LibraryState(
        shelf=(ONE, FOUR, VIDEO),
        analyzed=("r1", "r2"),
        removed=(Removed(MINE, ("r1",)), kept),
    )
    start = EMPTY.put(library).put(PlaybackState(Track("shelf:r2", "Video")))
    start = start.put(QueueState(items=(Entry("q1", "shelf:r2", "Video"),)))
    shelf = (ONE, MINE, FOUR)
    named = Entry("q1", "shelf:r2", "Mine", album_title="Mine", album_artist="Singer")
    done = replace(library, shelf=shelf, analyzed=("r1",), removed=(kept,))
    after = start.put(done).put(PlaybackState(Track("shelf:r2", "Mine")))
    assert run(start, Restore("r2")) == Outcome(
        after.put(QueueState(items=(named,))), effects=(SaveShelf(shelf),)
    )


def test_a_record_on_the_shelf_stays_and_one_the_app_let_go_of_refuses() -> None:
    start = EMPTY.put(LibraryState(shelf=SHELF, removed=(Removed(FOUR, ()),)))
    assert run(start, Restore("r2")) == Outcome(start)
    assert run(start, Restore("r9")) == Outcome(
        start, rejected=Rejected("restore.too_late")
    )
