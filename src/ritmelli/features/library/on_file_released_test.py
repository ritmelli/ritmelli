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
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage import effects as disk
from ritmelli.storage.effects import AudioReleased

FIRST = Located(ONE, ())
LAST = Located(RECORD, ("r1",), looking=1)
LEFT = State().put(LibraryState(removed=(FIRST, LAST)))
FOUND = disk.AudioFound(disk.FindAudio("two"), "library/two.webm")
DUE = Waited(replace(WAIT, lane="library.removed:two"), "2000")
FREE = AudioReleased(FOUND.stream, lane=r"library.file:library\two.webm")
AFTER = disk.FindAudio("two", lane="library.ack:two")


def test_each_file_the_sound_lets_go_of_goes_to_the_storage_with_its_stream() -> None:
    released = FileReleased("library/fixture0001.webm")
    assert file_released(State(), released) == Outcome(
        State(), effects=(AudioReleased("library/fixture0001.webm"),)
    )


def test_a_stopped_deck_releases_before_or_after_the_lookup_and_expiry() -> None:
    held = replace(LAST, releases=())
    start = LEFT.put(LibraryState(removed=(FIRST, held)))
    released = FileReleased(FOUND.stream)
    early = file_released(start, released)
    before = audio_found(file_released(early.state, FileReleased("else")).state, FOUND)
    stopped = audio_found(start, FOUND).state
    busy = waited(stopped, DUE)
    assert busy.effects == (DUE.of,)
    other = file_released(stopped, FileReleased("else"))
    assert other.effects == (AudioReleased("else"),)
    after = file_released(busy.state, released)
    due = waited(after.state, DUE)
    assert due.effects == waited(before.state, DUE).effects
    assert FREE not in let_go(stopped).effects
    delete = disk.DeleteAudio("two", False, lane=DUE.of.lane)
    assert due.effects == (delete, FREE, AFTER)
    missing = audio_missing(start, disk.AudioMissing(FOUND.of))
    assert waited(missing.state, DUE).effects == (delete, AFTER)
    gone = audio_missing(due.state, disk.AudioMissing(AFTER))
    assert gone.state[LibraryState].removed == (FIRST,)
    saving, effects = download(due.state, TWO.of.ref, "Two")
    assert effects[:2] == (Wait(0.0, lane=FREE.lane), DUE.of)
    assert audio_missing(saving, disk.AudioMissing(AFTER)).state == saving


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
    assert downloaded(known, TWO).effects == (SAVED,)
    idle = analysis_ended(known, "two").state
    assert waited(idle, DUE).effects == (FREE, AFTER)


def test_a_second_save_can_reuse_the_first_file_either_side_of_the_lookup() -> None:
    last = replace(LAST, streams=(FOUND.stream,))
    again = LEFT.put(LibraryState(removed=(FIRST, last)))
    saving, effects = download(again, TWO.of.ref, "Two")
    job = effects[-1]
    assert isinstance(job, DownloadAudio)
    assert effects[0] == Wait(0.0, lane=FREE.lane)
    reuse = replace(TWO, of=job, file="two.webm")
    second = replace(FOUND, stream="library/two.mock")
    before = downloaded(audio_found(saving, second).state, reuse)
    after = audio_found(downloaded(saving, reuse).state, second)
    assert before.state == after.state
    assert before.effects[0] == disk.DeleteAudio("two", True)
    other = AudioReleased(second.stream, lane=r"library.file:library\two.mock")
    assert waited(after.state, DUE).effects == (FREE, other, AFTER)
