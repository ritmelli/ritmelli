from dataclasses import replace
from pathlib import Path

import pytest

from ritmelli.audio.effects import DrawWaveform
from ritmelli.audio.feeder import Claims
from ritmelli.audio.feeder_test import Frozen
from ritmelli.audio.run_test import attached
from ritmelli.audio.run_test import detached as detached
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.on_analysis_failed import analysis_failed
from ritmelli.features.library.on_audio_missing import audio_missing
from ritmelli.features.library.on_resolved import resolved
from ritmelli.features.library.on_track_analyzed import track_analyzed
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.on_audio_found import audio_found
from ritmelli.features.playback.play_now import PlayNow
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.playback.waveform import Waveform
from ritmelli.features.queue.enqueue import Enqueue
from ritmelli.features.queue.on_deck_asked import deck_asked
from ritmelli.features.queue.state import DeckAsked
from ritmelli.features.transition.on_audio_found import audio_found as next_found
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.kernel import Effect, Event, State
from ritmelli.ports.analysis.effects import AnalysisFailed, AnalyzeTrack, TrackAnalyzed
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.storage.effects import (
    AudioFile,
    AudioFound,
    AudioMissing,
    AudioReleased,
    DeleteAudio,
    FindAudio,
    SaveShelf,
)
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.downloaded_again_test import SONG, download, files, plays
from ritmelli.testing import run as send

DECK = PlaybackState(Track(f"shelf:{SONG.id}", SONG.title, 180.0), "playing")


def _find(lookup: FindAudio) -> Event:
    events: list[Event] = []
    run.find_audio(lookup, events.append)
    return events[0]


def _stream(lane: str) -> str:
    found = _find(FindAudio(SONG.id, lane=lane))
    assert isinstance(found, AudioFound)
    return found.stream


def _waveform(playing: State) -> DrawWaveform:
    ask = send(playing, Waveform(f"shelf:{SONG.id}", "phone")).reply_on
    assert isinstance(ask, FindAudio)
    found = _find(ask)
    assert isinstance(found, AudioFound)
    draw = audio_found(playing, found).reply_on
    assert isinstance(draw, DrawWaveform)
    return draw


def _store(effects: tuple[Effect, ...]) -> None:
    for effect in effects:
        if isinstance(effect, SaveShelf):
            run.save_shelf(effect, list[Event]().append)
        if isinstance(effect, DeleteAudio):
            run.delete_audio(effect, list[Event]().append)


def _release(stream: str) -> None:
    run.audio_released(AudioReleased(stream), list[Event]().append)


def _exited(state: State, job: AnalyzeTrack) -> Waited:
    [pause] = analysis_failed(state, AnalysisFailed(job, "stopped")).effects
    assert isinstance(pause, Wait)
    return Waited(pause, "later")


def test_a_retry_on_a_stream_does_not_hold_a_replacement_or_its_old_name(
    tmp_path: Path,
) -> None:
    run.opened(tmp_path, State())
    download(tmp_path, "a.webm")
    song = replace(SONG, youtube_id=SONG.id)
    state = State().put(LibraryState((song,), analyzing=song.id))
    job = AnalyzeTrack(song.id, _stream("library.analyze"), lane="library.analyze")
    exited = _exited(state, job)
    Path(job.stream).unlink()
    [find] = waited(state, exited).effects
    assert isinstance(find, FindAudio)
    missing = _find(find)
    assert isinstance(missing, AudioMissing)
    [ask] = audio_missing(state, missing).effects
    assert isinstance(ask, Resolve)
    web = resolved(state, Resolved(ask, "https://example.org/stream"))
    download(tmp_path, "a.webm")
    gone = send(web.state, Delete(song.id))
    _store(gone.effects)
    assert not files(tmp_path)
    download(tmp_path, "a.webm")
    back = gone.state.put(replace(gone.state[LibraryState], shelf=(song,)))
    _store(send(back, Delete(song.id)).effects)
    assert not files(tmp_path)


@pytest.mark.parametrize("both_play", [False, True])
def test_only_the_files_given_to_the_sound_wait_after_two_deletes(
    tmp_path: Path, both_play: bool
) -> None:
    run.opened(tmp_path, State())
    download(tmp_path, "a.webm")
    sound, _ = attached()
    sound.claims = claims = Claims()
    first = _stream("deck.load")
    claims.hold(first)
    claims.drop(first)
    claims.hold(_stream("deck.load"))
    [late] = claims.released()
    _release(late.stream)
    playing = State().put(DECK).put(LibraryState(shelf=(SONG,)))
    _store(send(playing, Delete(SONG.id)).effects)
    download(tmp_path, "b.webm")
    second = _stream("quick.find")
    draw = _waveform(playing)
    if both_play:
        claims.hold(second)
    reader = claims.track(draw.stream, Frozen()) if both_play else None
    _store(send(playing, Delete(SONG.id)).effects)

    assert files(tmp_path) == ({"a.webm", "b.webm"} if both_play else {"a.webm"})
    claims.drop(first)
    [released] = claims.released()
    _release(released.stream)
    if reader:
        claims.drop(second)
        _release(second)
        assert files(tmp_path) == {"b.webm"}
        reader.close()
        [released] = claims.released()
        _release(released.stream)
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
    queued = find_next(send(back, Enqueue(id=SONG.id)).state)
    [ask_next] = queued.effects
    assert isinstance(ask_next, FindAudio)
    late = _find(ask_next)
    assert isinstance(late, AudioFound)
    gone = send(queued.state, Delete(SONG.id))
    _store(gone.effects)
    assert not next_found(gone.state, late).effects
    assert files(tmp_path) == {"a.webm"}
    download(tmp_path, "b.webm")
    if sound_first:
        _release(first.upper())
    else:
        ask = send(back, PlayNow(youtube_id="fixture0002")).events[0]
        assert isinstance(ask, DeckAsked)
        back = deck_asked(back, ask).state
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
    exited = _exited(third.state, job)
    download(tmp_path, "d.webm")
    missing = tmp_path / "library" / "d.webm"
    missing.unlink()
    download(tmp_path, "e.webm")
    missing.write_bytes(b"another song")
    retry = waited(third.state.put(back), exited)
    _store(retry.effects)
    assert files(tmp_path) == {"d.webm", "e.webm"}
