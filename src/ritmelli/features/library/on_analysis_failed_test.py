from dataclasses import replace

import pytest

from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.library.delete_test import held
from ritmelli.features.library.on_analysis_failed import analysis_failed
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.state import LibraryState, Record, Removed
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.kernel import Effect, Outcome, State
from ritmelli.ports.analysis.effects import AnalysisFailed, AnalyzeTrack
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.storage.effects import DeleteAudio, FindAudio, SaveShelf

ONE = Record("r1", "One", 200.0, None, None, None, "2000-01-01T00:00:00")
TWO = Record("r2", "Two", 180.0, None, None, None, "2000-01-01T00:00:00")
ANALYZE = AnalyzeTrack("r1", "memory:shelf:r1", lane="library.analyze")
FAILED = "RuntimeError: ffmpeg did not exit with code 0: 254"
EXITED = Waited(Wait(1.0, lane="library.analyze"), "2026-01-01T00:00:00+00:00")
AGAIN = Wait(600.0, lane="library.failed:r1")
LISTENED = LibraryState(
    shelf=(ONE,), listen_ref="shelf:r1", listen_from=30.0, listen_left=200.0
)
PLAYING = State().put(PlaybackState(Track("shelf:r1", "One"), "playing"))


@pytest.mark.parametrize(
    ("reason", "after", "looks"),
    [
        (FAILED, replace(LISTENED, analyzed=("r1",)), (AGAIN,)),
        ("stopped", replace(LISTENED, analyzing="r1"), (EXITED.of,)),
    ],
)
def test_a_failure_waits_ten_minutes_and_a_stopped_child_looks_again(
    reason: str, after: LibraryState, looks: tuple[Wait, ...]
) -> None:
    start = PLAYING.put(replace(LISTENED, analyzing="r1"))
    failed = analysis_failed(start, AnalysisFailed(ANALYZE, reason))
    assert failed == Outcome(PLAYING.put(after), effects=looks)
    assert waited(failed.state, EXITED).state == failed.state


@pytest.mark.parametrize(
    ("deck", "in_use"),
    [("shelf:r2", False), ("shelf:r1", True)],
)
def test_the_file_of_a_deleted_record_goes_after_ffmpeg_or_when_the_deck_lets_go(
    deck: str, in_use: bool
) -> None:
    start = State().put(PlaybackState(Track(deck, "One"), "playing"))
    kept = LibraryState(removed=(Removed(ONE, ()),))
    analyzing = start.put(replace(kept, analyzing="r1"))
    failed = analysis_failed(analyzing, AnalysisFailed(ANALYZE, "stopped"))
    assert failed == Outcome(analyzing, effects=(EXITED.of,))
    ended = waited(failed.state, EXITED)
    assert ended == Outcome(start.put(replace(kept, analyzed=("r1",))))
    deleted = waited(ended.state, Waited(held("r1"), EXITED.at))
    assert deleted == Outcome(
        start.put(LibraryState(analyzed=("r1",))),
        effects=(SaveShelf((), waiting=("r1",)), DeleteAudio("r1", in_use=in_use)),
    )


@pytest.mark.parametrize(
    ("deck", "analyzing", "asked"),
    [
        ("shelf:r1", "r1", (FindAudio("r1", lane="library.analyze"),)),
        ("shelf:r2", None, ()),
    ],
)
def test_each_failure_comes_back_ten_minutes_after_it_and_is_asked_on_the_deck(
    deck: str, analyzing: str | None, asked: tuple[Effect, ...]
) -> None:
    on_two = State().put(PlaybackState(Track("shelf:r2", "Two"), "playing"))
    holding = LibraryState(
        shelf=(ONE, TWO), listen_ref="shelf:r2", listen_left=180.0, analyzing="r1"
    )
    first = analysis_failed(on_two.put(holding), AnalysisFailed(ANALYZE, FAILED))
    assert first.effects == (FindAudio("r2", lane="library.analyze"), AGAIN)
    two = AnalyzeTrack("r2", "memory:shelf:r2", lane="library.analyze")
    second = analysis_failed(first.state, AnalysisFailed(two, FAILED))
    assert second.effects == (Wait(600.0, lane="library.failed:r2"),)
    library = replace(second.state[LibraryState], listen_ref=deck, listen_left=200.0)
    later = second.state.put(PlaybackState(Track(deck, "One"), "playing")).put(library)
    back = waited(later, Waited(AGAIN, "2026-01-01T00:10:00+00:00"))
    freed = replace(library, analyzed=("r2",), analyzing=analyzing)
    assert back == Outcome(later.put(freed), effects=asked, events=(TempoAsked(),))
