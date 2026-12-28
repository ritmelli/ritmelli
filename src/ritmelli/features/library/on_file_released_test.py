from dataclasses import replace

from ritmelli.audio.effects import FileReleased
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.delete_test import ONE, WAIT
from ritmelli.features.library.on_audio_found import audio_found
from ritmelli.features.library.on_audio_missing import audio_missing
from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.on_downloaded_test import RECORD, TWO
from ritmelli.features.library.on_file_released import file_released
from ritmelli.features.library.on_tracks_found import tracks_found
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.ops.analysis_ended import analysis_ended
from ritmelli.features.library.ops.download import download
from ritmelli.features.library.ops.let_go import Located, let_go
from ritmelli.features.library.state import DownloadAsked, LibraryState, Removed
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import SearchTracks, TracksFound
from ritmelli.storage import effects as disk
from ritmelli.storage.effects import AudioReleased
from ritmelli.testing import run

FOUND = disk.AudioFound(disk.FindAudio("two"), "library/two.webm")
M4A = replace(FOUND, stream="library/two.m4a")
DUE = Waited(replace(WAIT, lane="library.removed:two"), "2000")
FREE = AudioReleased(FOUND.stream, lane=r"library.file:library\two.webm")
AFTER = disk.FindAudio("two", lane="library.ack:two")
REF = TWO.of.ref
READY = disk.FindAudio(REF, lane="library.download:mock:two")
ASK = disk.SaveShelf((), asked=(DownloadAsked(REF, "Two"),))
DELETE = disk.DeleteAudio("two", False, lane=DUE.of.lane)


def test_each_file_the_sound_lets_go_of_goes_to_the_storage_with_its_stream() -> None:
    released = FileReleased("library/fixture0001.webm")
    assert file_released(State(), released) == Outcome(
        State(), effects=(AudioReleased("library/fixture0001.webm"),)
    )


def test_a_stopped_deck_releases_before_or_after_the_lookup_and_expiry() -> None:
    held = Located(RECORD, ("r1",), looking=1, reading=True)
    start = State().put(LibraryState(removed=(Removed(ONE, ()), held)))
    released = FileReleased(FOUND.stream)
    early = file_released(start, released)
    before = audio_found(file_released(early.state, FileReleased("else")).state, FOUND)
    closing = audio_found(start, FOUND).state
    busy = waited(closing, DUE)
    assert busy.effects == (DUE.of,)
    assert file_released(closing, FileReleased("cd")).effects == (AudioReleased("cd"),)
    due = waited(file_released(busy.state, released).state, DUE)
    assert due.effects == waited(before.state, DUE).effects == (DELETE, FREE, AFTER)
    assert FREE not in let_go(closing).effects
    assert DELETE not in let_go(due.state).effects
    missing = audio_missing(start, disk.AudioMissing(FOUND.of))
    assert waited(missing.state, DUE).effects == (DELETE, AFTER)
    ack = disk.AudioMissing(AFTER)
    assert audio_missing(State(), ack) == Outcome(State())
    remaining = audio_missing(due.state, ack).state[LibraryState].removed
    assert remaining == (Located(ONE, ()),)
    saving, effects = download(due.state, REF, "Two")
    assert effects == (Wait(0.0, lane=FREE.lane), DUE.of, ASK, READY)
    assert audio_missing(saving, ack).state == saving
    assert waited(saving, DUE).effects == (DUE.of,)
    assert audio_missing(saving, disk.AudioMissing(READY)).effects == (TWO.of,)


def test_a_second_save_can_reuse_the_first_of_two_files_awaiting_cleanup() -> None:
    left = run(LibraryState((RECORD,), analyzing="two"), Delete("two"))
    held = disk.DeleteAudio("two", True)
    assert left.effects == (FOUND.of, disk.SaveShelf(()), held, DUE.of)
    late = audio_found(downloaded(left.state, TWO).state, FOUND).state
    assert waited(late, DUE).effects == (DUE.of,)
    assert file_released(late, FileReleased(FOUND.stream)) == Outcome(late)
    assert waited(analysis_ended(late, "two").state, DUE).effects == (FREE, AFTER)
    ended = analysis_ended(left.state, "two")
    assert let_go(left.state).effects == ended.effects == ()
    assert waited(ended.state, DUE).effects == (DUE.of,)
    first = audio_found(ended.state, FOUND)
    assert waited(first.state, DUE).effects == (DELETE, FREE, AFTER)
    saving, effects = download(first.state, REF, "Two")
    hold = Wait(0.0, lane=FREE.lane)
    assert effects == (ASK, TWO.of)
    search = SearchTracks("two", 1, 0, tag="save")
    late_save = tracks_found(let_go(first.state).state, TracksFound(search, (TWO.hit,)))
    assert late_save.effects == (hold, DUE.of, ASK, READY)
    saved = downloaded(saving, replace(TWO, file="two.m4a"))
    second = run(waited(saved.state, DUE).state, Delete("two")).state
    assert download(second, REF, "Two")[1] == (hold, ASK, READY)
    due = waited(audio_found(second, M4A).state, DUE)
    other = AudioReleased(M4A.stream, lane=r"library.file:library\two.m4a")
    assert due.effects == (DELETE, FREE, other, AFTER)
    again, holds = download(due.state, REF, "Two")
    assert holds == (hold, Wait(0.0, lane=other.lane), DUE.of, ASK, READY)
    assert audio_found(again, replace(FOUND, of=READY)).effects == (TWO.of,)
    done = downloaded(again, replace(TWO, file="two.webm"))
    assert waited(done.state, DUE).effects == (FREE, other, AFTER)
