from dataclasses import replace

from ritmelli.audio.effects import FileReleased
from ritmelli.features.library.delete_test import ONE, WAIT
from ritmelli.features.library.on_audio_found import audio_found
from ritmelli.features.library.on_audio_missing import audio_missing
from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.on_downloaded_deck_test import RECORD, SAVED, TWO
from ritmelli.features.library.on_file_released import file_released
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.ops.download import download
from ritmelli.features.library.ops.let_go import Located
from ritmelli.features.library.state import LibraryState, Removed
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Waited
from ritmelli.storage import effects as disk
from ritmelli.storage.effects import AudioReleased

DECK = PlaybackState(Track("shelf:two", "Two"), "playing")
FIRST = Located(ONE, ())
LEFT = State().put(LibraryState(removed=(FIRST, Removed(RECORD, ("r1",)))))
FOUND = disk.AudioFound(disk.FindAudio("two"), "library/two.webm")
DUE = Waited(replace(WAIT, lane="library.removed:two"), "2000")
DROP = disk.DeleteAudio("two", True)
FREE = AudioReleased(FOUND.stream, lane="library.file:two.webm")
KEEP = disk.FindAudio("two", lane="library.file:two.mock")
AFTER = disk.FindAudio("two", lane="library.ack:two")


def test_each_file_the_sound_lets_go_of_goes_to_the_storage_with_its_stream() -> None:
    released = FileReleased("library/fixture0001.webm")
    assert file_released(State(), released) == Outcome(
        State(), (AudioReleased(released.stream, lane="library.file:fixture0001.webm"),)
    )


def test_the_save_overtakes_a_queued_delete_after_the_deck_lets_go() -> None:
    same = replace(FOUND, stream="library/two.mock")
    busy = waited(audio_found(LEFT, same).state.put(DECK), DUE)
    assert busy.effects == (DUE.of,)
    idle = busy.state.put(PlaybackState())
    assert file_released(idle, FileReleased(same.stream)) == Outcome(idle)
    assert audio_found(idle, same) == Outcome(idle)
    due = waited(idle, DUE)
    assert due.effects == (disk.DeleteAudio("two", False, lane=DUE.of.lane), AFTER)
    assert audio_missing(due.state, disk.AudioMissing(FOUND.of)) == Outcome(due.state)
    gone = audio_missing(due.state, disk.AudioMissing(AFTER)).state
    assert gone[LibraryState].removed == (FIRST,)
    saving, effects = download(due.state, TWO.of.ref, "Two")
    assert effects[0] == DUE.of
    assert saving[LibraryState].removed == busy.state[LibraryState].removed
    assert audio_missing(saving, disk.AudioMissing(AFTER)).state == saving
    assert downloaded(saving, TWO).effects == (SAVED,)


def test_another_format_releases_only_the_original_or_waits_for_sound() -> None:
    located = audio_found(LEFT, FOUND).state
    assert downloaded(located.put(DECK), TWO).effects == (DROP, SAVED, KEEP)
    done = downloaded(located, TWO)
    assert len(downloaded(done.state, replace(TWO, file="other")).effects) == 1
    assert done.effects == (DROP, SAVED, FREE, KEEP)
    assert waited(done.state, DUE).state[LibraryState].removed == (FIRST,)
    assert downloaded(LEFT, TWO).effects == (DROP, SAVED, KEEP)
    reused = disk.AudioFound(KEEP, "library/two.mock")
    cleared = AudioReleased(reused.stream, lane=KEEP.lane)
    assert audio_found(done.state.put(DECK), reused).effects == (cleared,)
    assert not audio_found(done.state.put(DECK), FOUND).effects
    assert audio_found(State(), FOUND).effects == (FREE,)
    assert file_released(done.state, FileReleased(FOUND.stream)).effects == (FREE,)
