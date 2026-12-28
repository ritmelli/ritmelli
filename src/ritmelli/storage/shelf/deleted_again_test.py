from dataclasses import replace
from pathlib import Path
from queue import SimpleQueue

import pytest

from ritmelli.audio import effects
from ritmelli.audio import run as audio
from ritmelli.audio.feeder_test import Frozen, opener
from ritmelli.audio.run_test import attached
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.run_waveform_test import attached as player
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.on_analysis_failed import analysis_failed
from ritmelli.features.library.on_analysis_failed_test import EXITED
from ritmelli.features.library.on_audio_missing import audio_missing
from ritmelli.features.library.on_resolved import resolved
from ritmelli.features.library.on_track_analyzed import track_analyzed
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.on_audio_found import audio_found
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.playback.waveform import Waveform
from ritmelli.features.queue.enqueue import Enqueue
from ritmelli.features.queue.on_deck_asked import deck_asked
from ritmelli.features.queue.state import DeckAsked
from ritmelli.features.transition.on_audio_found import audio_found as next_found
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.kernel import Effect, Event, State
from ritmelli.ports.analysis.effects import AnalysisFailed, AnalyzeTrack, TrackAnalyzed
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.storage import effects as disk
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.downloaded_again_test import SONG, download, files, plays
from ritmelli.testing import run as send

DECK = PlaybackState(Track(f"shelf:{SONG.id}", SONG.title, 180.0), "playing")
SHELF = State().put(LibraryState((SONG,)))
ANALYZING = State().put(LibraryState((SONG,), analyzing=SONG.id))
LANE = "library.analyze"


def _find[T: Event](lookup: Effect | None, kind: type[T]) -> T:
    assert isinstance(lookup, disk.FindAudio)
    events: list[Event] = []
    run.find_audio(lookup, events.append)
    [found] = events
    assert isinstance(found, kind)
    return found


def _store(effects: tuple[Effect, ...]) -> None:
    for effect in effects:
        if isinstance(effect, disk.SaveShelf):
            run.save_shelf(effect, list[Event]().append)
        if isinstance(effect, disk.DeleteAudio):
            run.delete_audio(effect, list[Event]().append)


def _delete(state: State) -> State:
    gone = send(state, Delete(SONG.id))
    _store(gone.effects)
    return gone.state


def _release(stream: str) -> None:
    run.audio_released(disk.AudioReleased(stream), list[Event]().append)


@pytest.fixture
def job(tmp_path: Path) -> AnalyzeTrack:
    run.opened(tmp_path, State())
    download(tmp_path, "a.webm")
    found = _find(disk.FindAudio(SONG.id, lane=LANE), disk.AudioFound)
    return AnalyzeTrack(SONG.id, found.stream, lane=LANE)


def test_a_retry_on_a_stream_frees_the_name(tmp_path: Path, job: AnalyzeTrack) -> None:
    song = replace(SONG, youtube_id=SONG.id)
    state = State().put(LibraryState((song,), analyzing=song.id))
    failed = analysis_failed(state, AnalysisFailed(job, "stopped"))
    Path(job.stream).unlink()
    missing = _find(waited(failed.state, EXITED).effects[0], disk.AudioMissing)
    [ask] = audio_missing(state, missing).effects
    assert isinstance(ask, Resolve)
    web = resolved(state, Resolved(ask, "https://example.org/stream"))
    assert web.effects == (replace(job, stream="https://example.org/stream"),)
    state = web.state
    for _ in range(2):
        download(tmp_path, "a.webm")
        gone = _delete(state)
        assert not files(tmp_path)
        state = gone.put(replace(gone[LibraryState], shelf=(song,)))


def test_a_phone_opening_the_second_file_is_its_only_reader(
    tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    run.opened(tmp_path, State())
    download(tmp_path, "a.webm")
    opening, posts = Frozen(), SimpleQueue[Event]()

    def wave(stream: str) -> Frozen:
        with open(stream, "rb"):
            opening.read(1)
        return opening

    sound = player(request, opener(Frozen()), wave, posts.put)
    first = _find(disk.FindAudio(SONG.id, lane="deck.load"), disk.AudioFound).stream
    play = effects.LoadDeck(first, 0, False, -12)
    audio.load_deck(play, posts.put)
    audio.stop_deck(effects.StopDeck(), posts.put)
    audio.load_deck(play, posts.put)
    sound.start()
    _delete(SHELF.put(DECK))
    assert posts.get(timeout=2) == effects.FileReleased(first)
    _release(first)
    download(tmp_path, "b.webm")
    _find(disk.FindAudio(SONG.id, lane="quick.find"), disk.AudioFound)
    _delete(SHELF.put(DECK))
    assert files(tmp_path) == {"a.webm"}
    download(tmp_path, "b.webm")
    ask = send(SHELF, Waveform(f"shelf:{SONG.id}", "phone"))
    draw = audio_found(SHELF, _find(ask.reply_on, disk.AudioFound)).reply_on
    assert isinstance(draw, effects.DrawWaveform)
    sound.waveform(draw.stream, lambda _, __: None, draw.kept, draw.wait)
    try:
        assert opening.reading.wait(2)
        _delete(SHELF)
        assert files(tmp_path) == {"a.webm", "b.webm"}
        audio.stop_deck(effects.StopDeck(), posts.put)
        assert posts.get(timeout=2) == effects.FileReleased(first)
        _release(first)
        assert files(tmp_path) == {"b.webm"}
    finally:
        opening.close()
    assert posts.get(timeout=2) == effects.FileReleased(draw.stream)
    _release(draw.stream)
    reopened, _ = run.opened(tmp_path, State())
    assert (reopened[LibraryState].shelf, files(tmp_path)) == ((), set())


@pytest.mark.parametrize("sound_first", [False, True])
def test_a_save_under_analysis_waits_for_the_last_reader(
    tmp_path: Path, job: AnalyzeTrack, sound_first: bool
) -> None:
    gone = _delete(ANALYZING.put(DECK))
    download(tmp_path, "b.webm")
    back = gone.put(replace(gone[LibraryState], shelf=(SONG,)))
    queued = find_next(send(back, Enqueue(id=SONG.id)).state)
    late = _find(queued.effects[0], disk.AudioFound)
    reader = None
    if sound_first:
        sound, posted = attached()
        claims = sound.claims
        plan = next_found(queued.state, late)
        prepare = plan.effects[-1]
        assert isinstance(prepare, effects.PrepareTransition)
        audio.prepare_transition(prepare, posted.append)
        _delete(plan.state)
        audio.drop_transition(effects.DropTransition(), posted.append)
        assert files(tmp_path) == {"a.webm", "b.webm"}
        sound.asked[0][1](-12)
        [released] = claims.released()
        _release(released.stream)
        _release(job.stream.upper())
        reader = claims.track(job.stream, Frozen())
    else:
        assert not next_found(_delete(queued.state), late).effects
        ask = DeckAsked(Track("youtube:fixture0002", "Next"), 0, False)
        back = deck_asked(back, ask).state
    assert files(tmp_path) == {"a.webm"}
    download(tmp_path, "b.webm")
    _store(track_analyzed(back, TrackAnalyzed(job, None, None, None)).effects)
    assert files(tmp_path) == {"a.webm", "b.webm"}
    if reader:
        reader.close()
    _release(job.stream)
    reopened, _ = run.opened(tmp_path, State())
    [record] = reopened[LibraryState].shelf
    assert (record.id, plays(), files(tmp_path)) == (SONG.id, "b.webm", {"b.webm"})


@pytest.mark.parametrize("late", [False, True])
def test_a_stopped_analysis_rechecks_readers(
    tmp_path: Path, job: AnalyzeTrack, late: bool
) -> None:
    first = _delete(ANALYZING)
    download(tmp_path, "b.webm")
    back = replace(first[LibraryState], shelf=(SONG,))
    second = _delete(first.put(back))
    assert files(tmp_path) == {"a.webm"}
    download(tmp_path, "c.webm")
    _store((disk.SaveShelf((SONG,), (disk.AudioFile(SONG.id, "a.webm"),)),))
    playing = _find(disk.FindAudio(SONG.id, lane="deck.load"), disk.AudioFound)
    third = _delete(second.put(back).put(DECK))
    assert files(tmp_path) == {"a.webm", "c.webm"}
    _release(playing.stream)
    assert files(tmp_path) == {"a.webm"}
    failed = analysis_failed(third, AnalysisFailed(job, "stopped"))
    assert failed.effects == (EXITED.of,)
    download(tmp_path, "d.webm")
    missing = tmp_path / "library" / "d.webm"
    missing.unlink()
    download(tmp_path, "e.webm")
    missing.write_bytes(b"another song")
    reader = attached()[0].claims.track(job.stream, Frozen()) if late else None
    retry = waited(failed.state.put(back), EXITED)
    _store(retry.effects)
    if reader:
        assert files(tmp_path) == {"a.webm", "d.webm", "e.webm"}
        reader.close()
        _release(job.stream)
    assert files(tmp_path) == {"d.webm", "e.webm"}
