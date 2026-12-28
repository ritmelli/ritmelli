from dataclasses import replace

from ritmelli.audio.effects import FileReleased
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.delete_test import ONE, WAIT
from ritmelli.features.library.on_audio_found import audio_found
from ritmelli.features.library.on_audio_missing import audio_missing
from ritmelli.features.library.on_download_progressed import download_progressed
from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.on_downloaded_deck_test import RECORD, SAVED, TWO
from ritmelli.features.library.on_file_released import file_released
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.ops.analysis_ended import analysis_ended
from ritmelli.features.library.ops.download import download, running
from ritmelli.features.library.ops.let_go import Located, let_go
from ritmelli.features.library.state import DownloadAsked, LibraryState
from ritmelli.features.playback.ops.play_stream_test import swapped
from ritmelli.features.playback.ops.stopped import stopped
from ritmelli.features.playback.state import PlaybackState, QuickSound, Track
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import DownloadAudio, DownloadProgressed
from ritmelli.storage import effects as disk
from ritmelli.storage.effects import AudioReleased
from ritmelli.testing import run

FIRST = Located(ONE, ())
LAST = Located(RECORD, ("r1",), looking=1)
LEFT = State().put(LibraryState(removed=(FIRST, LAST)))
FOUND = disk.AudioFound(disk.FindAudio("two"), "library/two.webm")
M4A = replace(FOUND, stream="library/two.m4a")
DUE = Waited(replace(WAIT, lane="library.removed:two"), "2000")
FREE = AudioReleased(FOUND.stream, lane=r"library.file:library\two.webm")
OTHER = AudioReleased(M4A.stream, lane=r"library.file:library\two.m4a")
AFTER = disk.FindAudio("two", lane="library.ack:two")


def test_each_file_the_sound_lets_go_of_goes_to_the_storage_with_its_stream() -> None:
    released = FileReleased("library/fixture0001.webm")
    assert file_released(State(), released) == Outcome(
        State(), effects=(AudioReleased("library/fixture0001.webm"),)
    )


def test_a_stopped_deck_releases_before_or_after_the_lookup_and_expiry() -> None:
    held = replace(LAST, reading=True)
    start = LEFT.put(LibraryState(removed=(FIRST, held)))
    released = FileReleased(FOUND.stream)
    early = file_released(start, released)
    before = audio_found(file_released(early.state, FileReleased("else")).state, FOUND)
    closing = audio_found(start, FOUND).state
    busy = waited(closing, DUE)
    assert busy.effects == (DUE.of,)
    other = file_released(closing, FileReleased("else"))
    assert other.effects == (AudioReleased("else"),)
    after = file_released(busy.state, released)
    due = waited(after.state, DUE)
    assert due.effects == waited(before.state, DUE).effects
    assert FREE not in let_go(closing).effects
    pending = replace(held, readers=(M4A.stream,))
    late = audio_found(start.put(LibraryState(removed=(pending,))), FOUND)
    one = file_released(late.state, released)
    assert waited(one.state, DUE).effects == (DUE.of,)
    delete = disk.DeleteAudio("two", False, lane=DUE.of.lane)
    assert due.effects == (delete, FREE, AFTER)
    missing = audio_missing(start, disk.AudioMissing(FOUND.of))
    assert waited(missing.state, DUE).effects == (delete, AFTER)
    gone = audio_missing(due.state, disk.AudioMissing(AFTER))
    assert gone.state[LibraryState].removed == (FIRST,)
    saving, effects = download(due.state, TWO.of.ref, "Two")
    assert effects[:2] == (Wait(0.0, lane=FREE.lane), DUE.of)
    assert audio_missing(saving, disk.AudioMissing(AFTER)).state == saving


def _delete_both_formats(deck: PlaybackState) -> State:
    start = State().put(LibraryState((RECORD,))).put(deck)
    first = audio_found(run(start, Delete("two")).state, FOUND).state
    saving = running(first, TWO.of.ref, "Two")
    saved = downloaded(saving, replace(TWO, file="two.m4a")).state
    if deck.on_top:
        stream = replace(deck, track=Track(TWO.of.ref, "Two"), status="playing")
        playing = swapped(saved.put(stream), M4A)
        early = file_released(playing, FileReleased(M4A.stream))
        assert early == Outcome(playing.put(saved[LibraryState]))
        saved = playing
    return run(saved, Delete("two")).state


def test_releasing_the_first_format_does_not_release_the_second_reader() -> None:
    sound = QuickSound("shelf:two", "Two", 0)
    deleted = _delete_both_formats(PlaybackState(on_top=(sound,)))
    both = audio_found(deleted, M4A).state
    one = file_released(both, FileReleased(FOUND.stream)).state
    quiet, _ = stopped(one)
    busy = waited(quiet, DUE)
    assert busy.effects == (DUE.of,)
    done = file_released(busy.state, FileReleased(M4A.stream)).state
    assert let_go(done).effects == (
        disk.DeleteAudio("two", False, lane=DUE.of.lane),
        FREE,
        OTHER,
    )


def test_a_format_change_keeps_the_input_even_when_the_lookup_finishes_late() -> None:
    measuring = LEFT.put(replace(LEFT[LibraryState], analyzing="two"))
    done = downloaded(measuring, TWO)
    assert done.effects == (disk.DeleteAudio("two", True), SAVED)
    assert waited(done.state, DUE).effects == (DUE.of,)
    assert waited(LEFT, DUE).effects == (DUE.of,)
    assert audio_missing(State(), disk.AudioMissing(AFTER)) == Outcome(State())
    known = audio_found(done.state, FOUND).state
    assert waited(known, DUE).effects == (DUE.of,)
    assert file_released(known, FileReleased(FOUND.stream)) == Outcome(known)
    link = "youtube:https://example.com/live"
    job = DownloadAudio(link, link)
    late = replace(TWO, of=job, file="two.m4a")
    duplicate = downloaded(running(known, link, "New"), late)
    assert duplicate.effects == (disk.SaveShelf((RECORD,), ended=(link,)),)
    assert duplicate.state[LibraryState].downloads[0].status == "done"
    ready = analysis_ended(duplicate.state, "two").state
    copy = disk.AudioFile("two", late.file)
    discard = disk.SaveShelf((RECORD,), (copy,), lane=DUE.of.lane)
    assert waited(ready, DUE).effects == (discard, FREE, AFTER)
    idle = analysis_ended(known, "two").state
    assert waited(idle, DUE).effects == (FREE, AFTER)


def test_a_second_save_can_reuse_the_first_file_either_side_of_the_lookup() -> None:
    again = _delete_both_formats(PlaybackState())
    saving, effects = download(again, TWO.of.ref, "Two")
    job = effects[-1]
    assert isinstance(job, DownloadAudio)
    assert effects[0] == Wait(0.0, lane=FREE.lane)
    reuse = replace(TWO, of=job, file="two.webm")
    before = downloaded(audio_found(saving, M4A).state, reuse)
    after = audio_found(downloaded(saving, reuse).state, M4A)
    assert before.state == after.state
    assert before.effects[0] == disk.DeleteAudio("two", True)
    assert waited(after.state, DUE).effects == (FREE, OTHER, AFTER)
    known = audio_found(again, M4A).state
    queued = waited(known, DUE)
    delete = disk.DeleteAudio("two", False, lane=DUE.of.lane)
    assert queued.effects == (delete, FREE, OTHER, AFTER)
    protected, sent = download(queued.state, TWO.of.ref, "Two")
    assert sent[:3] == (Wait(0.0, lane=FREE.lane), Wait(0.0, lane=OTHER.lane), DUE.of)
    assert audio_missing(protected, disk.AudioMissing(AFTER)).state == protected
    assert waited(downloaded(protected, reuse).state, DUE).effects == (
        FREE,
        OTHER,
        AFTER,
    )


def test_a_transfer_after_undo_and_another_delete_is_reused_or_cleaned_up() -> None:
    job = TWO.of
    held = replace(LAST, streams=(FOUND.stream,), looking=0, transfer=job.ref)
    start = LEFT.put(LibraryState(removed=(held,)))
    assert waited(start, DUE).effects == (DUE.of,)
    late = replace(TWO, file="two.m4a")
    finished = downloaded(start, late)
    copy = disk.AudioFile("two", late.file)
    assert finished.effects == ()
    assert finished.state[LibraryState].shelf == ()
    another = replace(finished.state[LibraryState], shelf=(ONE,))
    expired = waited(finished.state.put(another), DUE)
    assert expired.effects == (
        disk.DeleteAudio("two", True),
        disk.SaveShelf((ONE, RECORD), (copy,)),
        FOUND.of,
        disk.SaveShelf((ONE,)),
        disk.DeleteAudio("two", False, lane=DUE.of.lane),
        FREE,
        AFTER,
    )
    saving, _ = download(expired.state, job.ref, "New")
    known = audio_found(saving, M4A)
    reused = downloaded(known.state, TWO)
    assert waited(reused.state, DUE).effects == (FREE, OTHER, AFTER)
    renewed, _ = download(finished.state, job.ref, "New")
    done = downloaded(renewed, TWO)
    queued = waited(done.state, DUE)
    discard = disk.SaveShelf((RECORD,), (copy,), lane=DUE.of.lane)
    assert queued.effects == (discard, FREE, AFTER)
    acknowledged = audio_found(queued.state, replace(FOUND, of=AFTER))
    assert acknowledged.state[LibraryState].removed == ()
    progress = DownloadProgressed(job.job, 0.87)
    assert download_progressed(start, progress) == Outcome(start)
    again, sent = download(start, job.ref, "New")
    assert sent == (disk.SaveShelf((), asked=(DownloadAsked(job.ref, "New"),)),)
    progressed = download_progressed(again, progress).state
    assert progressed[LibraryState].downloads[0].progress == progress.progress
    saved = downloaded(progressed, late).state[LibraryState]
    assert saved.shelf == (RECORD,) and saved.downloads[0].status == "done"
