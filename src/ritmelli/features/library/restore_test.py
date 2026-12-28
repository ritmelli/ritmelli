from dataclasses import replace

from ritmelli.features.library import on_download_failed_test as failed
from ritmelli.features.library import on_file_released_test as audio
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.delete_test import LIBRARY, ONE, THREE, TWO
from ritmelli.features.library.ops.let_go import Located
from ritmelli.features.library.restore import Restore
from ritmelli.features.library.state import LibraryState, Record, Removed
from ritmelli.features.library.tuning import KEPT_AFTER_DELETE
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.spread_tempo_test import EMPTY, VIDEO
from ritmelli.features.queue.ops.stream_failed import stream_failed
from ritmelli.features.queue.state import DeckAsked, Entry, QueueState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage.effects import AudioFile, FindAudio, SaveShelf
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
    video = replace(mine, id="bbbbbbbbbbb", duration=180.0)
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
    refused = stream_failed(saving.put(deck), "HTTP Error 403", None).state
    assert not run(refused.put(PlaybackState()), undo).events
    assert not run(refused.put(replace(deck, starting=False)), undo).events
    other = replace(deck, track=Track(VIDEO, "Other"))
    assert not run(refused.put(other), undo).events
    restored = run(refused, undo)
    assert restored.effects == (
        SaveShelf((video,), ended=(job.ref,)),
        Wait(0.0, lane=f"library.removed:{video.id}"),
    )
    saved_track = replace(
        track,
        ref=f"shelf:{video.id}",
        title="Mine",
        duration=video.duration,
        video=video.id,
    )
    ask = DeckAsked(saved_track, 42.0, True, paused=True)
    assert restored.events == (ask,)
    loading, find = load(restored.state, ask.track, ask.start, ask.repeat)
    assert find == FindAudio(video.id, lane="deck.load")
    _late_replies(loading, video, job)


def _late_replies(back: State, video: Record, job: DownloadAudio) -> None:
    assert back[LibraryState].downloads == (failed.THREE,)
    kept = Located(video, (), phase="waiting", looking=1)
    clear = back.put(replace(back[LibraryState], removed=(kept,)))
    failure = replace(failed.FAILED, of=job)
    assert failed.download_failed(back, failure) == Outcome(clear)
    hit = replace(audio.TWO.hit, ref=job.ref)
    late = replace(audio.TWO, of=job, hit=hit, file="new.m4a")
    copy = SaveShelf((video,), (AudioFile(video.id, late.file),))
    assert audio.downloaded(back, late) == Outcome(clear, (copy,))
    gone = run(back, Delete(video.id))
    held = audio.downloaded(gone.state, late)
    undo = run(held.state, Restore(video.id))
    assert undo.effects == (
        SaveShelf((video,), ended=(job.ref,)),
        copy,
        Wait(0.0, lane=f"library.removed:{video.id}"),
    )
    assert undo.state[LibraryState].removed == (replace(kept, looking=2),)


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
