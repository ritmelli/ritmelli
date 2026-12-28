from dataclasses import replace

from ritmelli.audio.effects import FileReleased
from ritmelli.features.library.delete_test import ONE, WAIT
from ritmelli.features.library.on_audio_found import audio_found
from ritmelli.features.library.on_audio_missing import audio_missing
from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.on_downloaded_deck_test import RECORD, SAVED, TWO
from ritmelli.features.library.on_file_released import file_released
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.ops.analysis_ended import analysis_ended
from ritmelli.features.library.ops.download import download
from ritmelli.features.library.ops.let_go import Located, let_go
from ritmelli.features.library.state import LibraryState, Removed
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.storage import effects as disk
from ritmelli.storage.effects import AudioReleased

FIRST = Located(ONE, ())
LAST = Located(RECORD, ("r1",), looking=1)
LEFT = State().put(LibraryState(removed=(FIRST, LAST)))
FOUND = disk.AudioFound(disk.FindAudio("two"), "library/two.webm")
M4A = replace(FOUND, stream="library/two.m4a")
DUE = Waited(replace(WAIT, lane="library.removed:two"), "2000")
FREE = AudioReleased(FOUND.stream, lane=r"library.file:library\two.webm")
AFTER = disk.FindAudio("two", lane="library.ack:two")


def test_each_file_the_sound_lets_go_of_goes_to_the_storage_with_its_stream() -> None:
    released = FileReleased("library/fixture0001.webm")
    assert file_released(State(), released) == Outcome(
        State(), effects=(AudioReleased("library/fixture0001.webm"),)
    )


def test_a_stopped_deck_releases_before_or_after_the_lookup_and_expiry() -> None:
    held = replace(LAST, reading=True)
    start = LEFT.put(LibraryState(removed=(Removed(ONE, ()), held)))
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
    pending = replace(held, streams=(FOUND.stream,), readers=(M4A.stream,))
    late = audio_found(start.put(LibraryState(removed=(pending,))), FOUND)
    one = file_released(late.state, released)
    assert waited(one.state, DUE).effects == (DUE.of,)
    both = file_released(one.state, FileReleased(M4A.stream))
    delete = disk.DeleteAudio("two", False, lane=DUE.of.lane)
    assert due.effects == (delete, FREE, AFTER)
    assert waited(both.state, DUE).effects == (delete, FREE, FREE, AFTER)
    missing = audio_missing(start, disk.AudioMissing(FOUND.of))
    assert waited(missing.state, DUE).effects == (delete, AFTER)
    gone = audio_missing(due.state, disk.AudioMissing(AFTER))
    assert gone.state[LibraryState].removed == (FIRST,)
    saving, effects = download(due.state, TWO.of.ref, "Two")
    assert effects[:2] == (Wait(0.0, lane=FREE.lane), DUE.of)
    assert audio_missing(saving, disk.AudioMissing(AFTER)).state == saving
    assert waited(saving, DUE).effects == (DUE.of,)
    again = downloaded(saving, TWO)
    assert again.effects == (disk.DeleteAudio("two", True), SAVED)
    assert downloaded(again.state, TWO).effects == (SAVED,)
    assert waited(again.state, DUE).effects == (FREE, AFTER)
    assert download(LEFT, TWO.of.ref, "Two")[1][0] == effects[-2]


def test_a_format_change_keeps_the_input_even_when_the_lookup_finishes_late() -> None:
    measuring = LEFT.put(LibraryState(analyzing="two", removed=(LAST,)))
    done = downloaded(measuring, TWO)
    assert done.effects == (disk.DeleteAudio("two", True), SAVED)
    assert waited(done.state, DUE).effects == (DUE.of,)
    assert waited(LEFT, DUE).effects == (DUE.of,)
    assert audio_missing(State(), disk.AudioMissing(AFTER)) == Outcome(State())
    known = audio_found(done.state, FOUND).state
    assert waited(known, DUE).effects == (DUE.of,)
    assert file_released(known, FileReleased(FOUND.stream)) == Outcome(known)
    idle = analysis_ended(known, "two").state
    assert waited(idle, DUE).effects == (FREE, AFTER)
