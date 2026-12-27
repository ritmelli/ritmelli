from dataclasses import replace

from ritmelli.features.library.delete import Delete
from ritmelli.features.library.delete_test import ONE, THREE, TWO
from ritmelli.features.library.on_download_failed_test import ERROR, RUNNING
from ritmelli.features.library.restore import Restore
from ritmelli.features.library.state import LibraryState, Removed
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.spread_tempo_test import EMPTY
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Outcome, Rejected
from ritmelli.storage.effects import SaveShelf
from ritmelli.testing import run

VIDEO = replace(TWO, title="Video", youtube_id="bbbbbbbbbbb")
MINE = replace(VIDEO, title="Mine", album_title="Mine", album_artist="Singer", plays=3)
FOUR = replace(THREE, id="r4", title="Four")
SHELF = (ONE, MINE, THREE)


def test_two_records_deleted_and_put_back_in_any_order_take_their_places() -> None:
    streamed = PlaybackState(Track("youtube:bbbbbbbbbbb", "Video"), "playing")
    start = EMPTY.put(LibraryState(shelf=SHELF)).put(streamed)
    down = run(run(start, Delete("r2")).state, Delete("r3")).state
    up = run(run(start, Delete("r3")).state, Delete("r2")).state
    assert run(run(down, Restore("r2")).state, Restore("r3")).state == start
    assert run(run(down, Restore("r3")).state, Restore("r2")).state == start
    assert run(run(up, Restore("r2")).state, Restore("r3")).state == start
    assert run(run(up, Restore("r3")).state, Restore("r2")).state == start


def test_a_record_saved_again_gives_place_and_name_to_the_one_of_before() -> None:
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
    saved = SaveShelf(shelf, ended=("youtube:bbbbbbbbbbb",))
    expected = after.put(QueueState(items=(named,)))
    assert run(start, Restore("r2")) == Outcome(expected, effects=(saved,))
    for job in (ERROR, RUNNING):
        removed = LibraryState(downloads=(job,), removed=(Removed(MINE, ()),))
        assert run(removed, Restore("r2")).effects == (replace(saved, shelf=(MINE,)),)


def test_a_record_on_the_shelf_stays_and_one_the_app_let_go_of_refuses() -> None:
    start = EMPTY.put(LibraryState(shelf=SHELF, removed=(Removed(FOUR, ()),)))
    assert run(start, Restore("r2")) == Outcome(start)
    assert run(start, Restore("r4")).effects == (SaveShelf((FOUR, *SHELF)),)
    assert run(start, Restore("r9")) == Outcome(
        start, rejected=Rejected("restore.too_late")
    )
