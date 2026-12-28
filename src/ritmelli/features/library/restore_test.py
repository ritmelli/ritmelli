from dataclasses import replace
from datetime import timedelta

from ritmelli.features.library import on_download_failed_test as failed
from ritmelli.features.library import on_file_released_test as audio
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.delete_test import LIBRARY, ONE, THREE, TWO, WAIT
from ritmelli.features.library.ops.let_go import Located
from ritmelli.features.library.restore import Restore
from ritmelli.features.library.state import LibraryState, Removed
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.spread_tempo_test import EMPTY, VIDEO
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Outcome, Rejected
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage.effects import AudioFile, SaveShelf
from ritmelli.testing import run


def test_two_deletions_in_either_order_leave_both_places_open() -> None:
    start = EMPTY.put(LIBRARY).put(PlaybackState(Track(VIDEO, "Mix"), "playing"))
    down = run(run(start, Delete("r1")).state, Delete("r2")).state
    up = run(run(start, Delete("r2")).state, Delete("r1")).state
    one = run(run(down, Restore("r1")).state, Restore("r2")).state
    two = run(run(up, Restore("r2")).state, Restore("r1")).state
    assert one[LibraryState].shelf == two[LibraryState].shelf == LIBRARY.shelf
    assert one[PlaybackState] == two[PlaybackState] == start[PlaybackState]


def test_undo_replaces_a_new_copy_and_ends_the_video_retry_even_mid_download() -> None:
    mine = replace(TWO, title="Mine", plays=3, youtube_id="bbbbbbbbbbb")
    gone = (Removed(ONE, ()), Removed(mine, ("r1",)))
    library = LibraryState((THREE, TWO), (failed.ERROR,), analyzed=("r2", "r3"))
    start = EMPTY.put(replace(library, removed=gone))
    start = start.put(PlaybackState(Track("shelf:r2", "Two")))
    start = start.put(QueueState(items=(Entry("q1", "shelf:r2", "Two"),)))
    saved = SaveShelf((mine, THREE), ended=(failed.TWO,))
    done = run(start, Restore("r2"))
    assert done.effects == (saved, Wait(0.0, lane="library.removed:r2"))
    left = (Located(ONE, ()), Located(mine, ("r1",), phase="waiting"))
    after = LibraryState(saved.shelf, analyzed=("r3",), removed=left)
    assert done.state[LibraryState] == after
    assert done.state[PlaybackState].track == Track("shelf:r2", "Mine")
    assert done.state[QueueState].items == (Entry("q1", "shelf:r2", "Mine"),)
    video = replace(mine, id="bbbbbbbbbbb")
    deleted = run(LibraryState((video,), (failed.THREE,)), Delete(video.id))
    saving, effects = audio.download(deleted.state, failed.TWO, "New")
    job = effects[-1]
    assert isinstance(job, DownloadAudio) and job.lane == f"library.save:{failed.TWO}"
    back = run(saving, Restore(video.id)).state
    assert back[LibraryState].downloads == (failed.THREE,)
    assert failed.download_failed(back, replace(failed.FAILED, of=job)) == Outcome(back)
    hit = replace(audio.TWO.hit, ref=job.ref)
    late = replace(audio.TWO, of=job, hit=hit, file="new.m4a")
    copy = SaveShelf((video,), (AudioFile(video.id, late.file),))
    assert audio.downloaded(back, late) == Outcome(back, (copy,))


def test_late_undo_leaves_the_new_copy_for_the_next_delete_and_undo() -> None:
    assert timedelta(seconds=WAIT.seconds) == timedelta(minutes=1)
    found = audio.audio_found(audio.LEFT, audio.FOUND).state
    busy = replace(found[LibraryState], downloads=(failed.RUNNING,))
    late = audio.waited(found.put(busy), audio.DUE)
    assert late.effects == (audio.DUE.of,)
    edited = replace(audio.RECORD, title="Edit")
    start = EMPTY.put(replace(late.state[LibraryState], shelf=(edited,)))
    assert run(start, Restore("two")) == Outcome(start)
    assert run(late.state, Restore("two")).rejected == Rejected("restore.too_late")
    assert run(start, Restore("r9")).rejected == Rejected("restore.too_late")
    again = run(start, Delete("two"))
    last = Located(edited, ("r1",), (audio.FOUND.stream,), looking=1)
    assert again.state[LibraryState].removed == (audio.FIRST, last)
    assert run(again.state, Restore("two")).effects[0] == SaveShelf((edited,))
