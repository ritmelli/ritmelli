from dataclasses import replace

from ritmelli.features.library.delete import Delete
from ritmelli.features.library.delete_test import LIBRARY, ONE, THREE, TWO
from ritmelli.features.library.on_download_failed_test import ERROR, RUNNING
from ritmelli.features.library.on_file_released_test import DUE, LEFT, RECORD, waited
from ritmelli.features.library.restore import Restore
from ritmelli.features.library.state import LibraryState, Removed
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.spread_tempo_test import EMPTY, VIDEO
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Outcome, Rejected
from ritmelli.ports.clock.effects import Wait
from ritmelli.storage.effects import SaveShelf
from ritmelli.testing import run


def test_two_deletions_in_either_order_leave_both_places_open() -> None:
    start = EMPTY.put(LIBRARY).put(PlaybackState(Track(VIDEO, "Mix"), "playing"))
    down = run(run(start, Delete("r1")).state, Delete("r2")).state
    up = run(run(start, Delete("r2")).state, Delete("r1")).state
    assert run(run(down, Restore("r1")).state, Restore("r2")).state == start
    assert run(run(up, Restore("r2")).state, Restore("r1")).state == start


def test_undo_replaces_a_new_copy_renames_it_and_ends_the_video_retry() -> None:
    mine = replace(TWO, title="Mine", plays=3, youtube_id="bbbbbbbbbbb")
    gone = (Removed(ONE, ()), Removed(mine, ("r1",)))
    library = LibraryState((THREE, TWO), (ERROR,), analyzed=("r2", "r3"), removed=gone)
    start = EMPTY.put(library).put(PlaybackState(Track("shelf:r2", "Two")))
    start = start.put(QueueState(items=(Entry("q1", "shelf:r2", "Two"),)))
    saved = SaveShelf((mine, THREE), ended=("youtube:bbbbbbbbbbb",))
    done = run(start, Restore("r2"))
    assert done.effects == (saved, Wait(0.0, lane="library.removed:r2"))
    after = LibraryState(saved.shelf, (ERROR,), analyzed=("r3",), removed=gone[:1])
    assert done.state[LibraryState] == after
    assert done.state[PlaybackState].track == Track("shelf:r2", "Mine")
    assert done.state[QueueState].items == (Entry("q1", "shelf:r2", "Mine"),)


def test_late_undo_leaves_the_new_copy_for_the_next_delete_and_undo() -> None:
    busy = replace(LEFT[LibraryState], downloads=(RUNNING,))
    late = waited(EMPTY.put(busy), DUE)
    assert late.effects == (DUE.of,)
    edited = replace(RECORD, title="Edit")
    start = EMPTY.put(replace(late.state[LibraryState], shelf=(edited,)))
    assert run(start, Restore("two")) == Outcome(start)
    assert run(late.state, Restore("two")).rejected == Rejected("restore.too_late")
    assert run(start, Restore("r9")).rejected == Rejected("restore.too_late")
    again = run(start, Delete("two"))
    assert run(again.state, Restore("two")).effects[0] == SaveShelf((edited,))
