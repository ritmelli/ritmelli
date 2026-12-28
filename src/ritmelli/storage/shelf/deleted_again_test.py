from dataclasses import replace
from pathlib import Path

import pytest

from ritmelli.features.library.delete import Delete
from ritmelli.features.library.on_track_analyzed import track_analyzed
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.kernel import Effect, Event, State
from ritmelli.ports.analysis.effects import AnalyzeTrack, TrackAnalyzed
from ritmelli.storage.effects import (
    AudioFile,
    AudioFound,
    AudioReleased,
    DeleteAudio,
    FindAudio,
    SaveShelf,
)
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.downloaded_again_test import SONG, download, files, plays
from ritmelli.testing import run as send

DECK = PlaybackState(Track(f"shelf:{SONG.id}", SONG.title), "playing")


def _stream(lane: str) -> str:
    events: list[Event] = []
    run.find_audio(FindAudio(SONG.id, lane=lane), events.append)
    [found] = events
    assert isinstance(found, AudioFound)
    return found.stream


def _store(effects: tuple[Effect, ...]) -> None:
    for effect in effects:
        if isinstance(effect, SaveShelf):
            run.save_shelf(effect, list[Event]().append)
        if isinstance(effect, DeleteAudio):
            run.delete_audio(effect, list[Event]().append)


def _release(stream: str) -> None:
    run.audio_released(AudioReleased(stream), list[Event]().append)


def test_replacing_a_missing_file_does_not_schedule_its_name_for_deletion(
    tmp_path: Path,
) -> None:
    run.opened(tmp_path, State())
    download(tmp_path, "a.webm")
    original = tmp_path / "library" / "a.webm"
    original.unlink()
    download(tmp_path, "b.webm")
    original.write_bytes(b"another song")
    _store((SaveShelf(()), DeleteAudio(SONG.id, in_use=False)))

    assert files(tmp_path) == {"a.webm"}


@pytest.mark.parametrize("both_play", [False, True])
def test_only_the_files_given_to_the_sound_wait_after_two_deletes(
    tmp_path: Path, both_play: bool
) -> None:
    run.opened(tmp_path, State())
    download(tmp_path, "a.webm")
    first = _stream("deck.load")
    playing = State().put(DECK).put(LibraryState(shelf=(SONG,)))
    _store(send(playing, Delete(SONG.id)).effects)
    download(tmp_path, "b.webm")
    assert plays() == "b.webm"
    assert Path(_stream("library.analyze")).name == "b.webm"
    second = _stream("quick.find") if both_play else None
    _store(send(playing, Delete(SONG.id)).effects)

    assert files(tmp_path) == ({"a.webm", "b.webm"} if both_play else {"a.webm"})
    _release(first)
    if second:
        assert files(tmp_path) == {"b.webm"}
        _release(second)
    reopened, _ = run.opened(tmp_path, State())
    assert (reopened[LibraryState].shelf, files(tmp_path)) == ((), set())


@pytest.mark.parametrize("sound_first", [False, True])
def test_a_save_during_analysis_keeps_only_the_new_file_after_both_readers_finish(
    tmp_path: Path, sound_first: bool
) -> None:
    run.opened(tmp_path, State())
    download(tmp_path, "a.webm")
    first = _stream("deck.load")
    job = AnalyzeTrack(SONG.id, _stream("library.analyze"), lane="library.analyze")
    library = LibraryState(shelf=(SONG,), analyzing=SONG.id)
    playing = State().put(DECK).put(library)
    deleted = send(playing, Delete(SONG.id))
    _store(deleted.effects)
    download(tmp_path, "b.webm")
    back = deleted.state.put(replace(deleted.state[LibraryState], shelf=(SONG,)))
    if sound_first:
        _release(first.upper())
    assert files(tmp_path) == {"a.webm", "b.webm"}
    _store(track_analyzed(back, TrackAnalyzed(job, None, None, None)).effects)
    if not sound_first:
        assert files(tmp_path) == {"a.webm", "b.webm"}
        _release(first)

    reopened, _ = run.opened(tmp_path, State())
    [record] = reopened[LibraryState].shelf
    assert (record.id, plays(), files(tmp_path)) == (SONG.id, "b.webm", {"b.webm"})


def test_deleting_a_new_copy_does_not_wait_for_analysis_of_the_first(
    tmp_path: Path,
) -> None:
    run.opened(tmp_path, State())
    download(tmp_path, "a.webm")
    job = AnalyzeTrack(SONG.id, _stream("library.analyze"), lane="library.analyze")
    library = LibraryState(shelf=(SONG,), analyzing=SONG.id)
    first = send(State().put(library), Delete(SONG.id))
    _store(first.effects)
    download(tmp_path, "b.webm")
    back = replace(first.state[LibraryState], shelf=(SONG,))
    second = send(first.state.put(back), Delete(SONG.id))
    _store(second.effects)
    assert files(tmp_path) == {"a.webm"}

    download(tmp_path, "c.webm")
    _store((SaveShelf((SONG,), (AudioFile(SONG.id, "a.webm"),)),))
    assert files(tmp_path) == {"a.webm", "c.webm"}
    playing = _stream("deck.load")
    third = send(second.state.put(back).put(DECK), Delete(SONG.id))
    _store(third.effects)
    assert files(tmp_path) == {"a.webm", "c.webm"}
    _release(playing)
    assert files(tmp_path) == {"a.webm"}
    _store(track_analyzed(third.state, TrackAnalyzed(job, None, None, None)).effects)
    reopened, _ = run.opened(tmp_path, State())
    assert (reopened[LibraryState].shelf, files(tmp_path)) == ((), set())
