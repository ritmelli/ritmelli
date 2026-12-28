from dataclasses import replace

from ritmelli.features.library import on_download_failed_test as failed
from ritmelli.features.library import on_file_released_test as audio
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.delete_test import LIBRARY, ONE, THREE, TWO
from ritmelli.features.library.ops.let_go import Located
from ritmelli.features.library.restore import Restore
from ritmelli.features.library.state import LibraryState, Record, Removed
from ritmelli.features.library.tuning import KEPT_AFTER_DELETE
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.spread_tempo_test import EMPTY, VIDEO
from ritmelli.features.queue.ops.stream_failed import stream_failed
from ritmelli.features.queue.state import Entry, QueueState, RecordReady
from ritmelli.kernel import Outcome, Rejected, State, message
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import DownloadAudio, Downloaded
from ritmelli.storage.effects import (
    AudioFile,
    AudioFound,
    AudioMissing,
    FindAudio,
    SaveShelf,
)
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
    active = replace(start[LibraryState], downloads=(failed.RUNNING,))
    back = run(start.put(active), Restore(mine.id))
    hit = replace(audio.TWO.hit, ref=failed.TWO)
    late = replace(audio.TWO, of=failed.FAILED.of, hit=hit, file="new.m4a")
    kept = replace(left[1], copy=AudioFile(mine.id, late.file))
    expected = done.state.put(replace(after, removed=(left[0], kept)))
    assert audio.downloaded(back.state, late) == Outcome(expected)
    _waiting_deck(replace(mine, id="bbbbbbbbbbb", duration=180.0), late)


def _waiting_deck(video: Record, late: Downloaded) -> None:
    deleted = run(LibraryState((video,), (failed.THREE,)), Delete(video.id))
    saving, effects = audio.download(deleted.state, failed.TWO, "New")
    job = effects[-1]
    assert isinstance(job, DownloadAudio) and job.lane == f"library.save:{failed.TWO}"
    track = Track(job.ref, "New", similar=True, seed_title="Mix")
    deck = PlaybackState(
        track, "paused", repeat=True, anchor=Anchor(0, 42.0), starting=True
    )
    undo = Restore(video.id)
    assert not run(saving.put(deck), undo).events
    error = message("ritmelli.features.queue", "queue.stream_refused", detail="403")
    refused = stream_failed(saving.put(deck), "HTTP Error 403", error).state
    assert not run(refused.put(PlaybackState()), undo).events
    assert not run(refused.put(replace(deck, starting=False)), undo).events
    other = replace(deck, track=Track(VIDEO, "Other"))
    assert not run(refused.put(other), undo).events
    restored = run(refused, undo)
    assert restored.effects == (
        SaveShelf((video,), ended=(job.ref,)),
        Wait(0.0, lane=f"library.removed:{video.id}"),
    )
    assert restored.events == (RecordReady(track.ref, video, error),)
    failure = replace(failed.FAILED, of=job)
    before = run(failed.download_failed(refused, failure).state, undo)
    assert before.events == restored.events
    assert before.state == failed.download_failed(restored.state, failure).state
    _late_replies(restored.state, video, replace(late, of=job))


def _late_replies(back: State, video: Record, late: Downloaded) -> None:
    job = late.of
    assert back[LibraryState].downloads == (failed.THREE,)
    kept = Located(video, (), phase="waiting", looking=1)
    clear = back.put(replace(back[LibraryState], removed=(kept,)))
    failure = replace(failed.FAILED, of=job)
    assert failed.download_failed(back, failure) == Outcome(clear)
    copy = AudioFile(video.id, late.file)
    extra = replace(kept, copy=copy)
    waiting = replace(clear[LibraryState], removed=(extra,))
    assert audio.downloaded(back, late) == Outcome(clear.put(waiting))
    gone = run(back, Delete(video.id))
    held = audio.downloaded(gone.state, late)
    undo = run(held.state, Restore(video.id))
    assert undo.effects == (
        SaveShelf((video,), ended=(job.ref,)),
        Wait(0.0, lane=f"library.removed:{video.id}"),
    )
    assert undo.state[LibraryState].removed == (replace(extra, looking=2),)
    other = DownloadAudio(failed.THREE.id, failed.THREE.id)
    finished = failed.download_failed(undo.state, replace(failed.FAILED, of=other))
    found = AudioFound(FindAudio(video.id), "library/mine.webm")
    known = audio.audio_found(audio.audio_found(finished.state, found).state, found)
    timer = undo.effects[-1]
    assert isinstance(timer, Wait)
    queued = audio.waited(known.state, Waited(timer, "now"))
    discard = SaveShelf((video,), (copy,), lane=timer.lane)
    assert queued.effects[0] == discard
    deleted = run(queued.state, Delete(video.id))
    assert deleted.effects[-1].lane == discard.lane
    saving, sent = audio.download(deleted.state, job.ref, "New")
    check = FindAudio(video.id, lane=job.lane)
    assert sent[-1] == check
    known = audio.audio_found(saving, found)
    started = audio.audio_missing(known.state, AudioMissing(check))
    assert started == Outcome(known.state, (job,))
    assert audio.audio_found(known.state, replace(found, of=check)) == started
    reused = audio.downloaded(started.state, late)
    shelf = reused.state[LibraryState].shelf
    assert reused.effects[-1] == SaveShelf(shelf, (copy,), ended=(job.ref,))
    assert audio.let_go(reused.state).effects[0] == replace(discard, shelf=shelf)


def test_late_undo_leaves_the_new_copy_for_the_next_delete_and_undo() -> None:
    library = LibraryState((audio.RECORD,), (failed.RUNNING,), removed=(audio.FIRST,))
    deleted = run(library, Delete("two"))
    timer = deleted.effects[-1]
    assert isinstance(timer, Wait) and timer.seconds == KEPT_AFTER_DELETE
    found = audio.audio_found(deleted.state, audio.FOUND).state
    late = audio.waited(found, Waited(timer, "now"))
    assert late.effects == (timer,)
    edited = replace(audio.RECORD, title="Edit")
    start = EMPTY.put(replace(late.state[LibraryState], shelf=(edited,)))
    assert run(start, Restore("two")) == Outcome(start)
    assert run(late.state, Restore("two")).rejected == Rejected("restore.too_late")
    assert run(start, Restore("r9")).rejected == Rejected("restore.too_late")
    again = run(start, Delete("two"))
    last = Located(edited, ("r1",), (audio.FOUND.stream,), looking=1)
    assert again.state[LibraryState].removed == (audio.FIRST, last)
    assert run(again.state, Restore("two")).effects[0] == SaveShelf((edited,))
