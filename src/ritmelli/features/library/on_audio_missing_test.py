from dataclasses import replace

import pytest

from ritmelli.features.library.on_audio_missing import audio_missing
from ritmelli.features.library.on_resolved import resolved
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.kernel import Effect, Outcome, State
from ritmelli.ports.analysis.effects import AnalyzeTrack
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.storage.effects import AudioMissing, DeleteAudio, FindAudio

ONE = Record("r1", "One", 200.0, None, None, None, "2000-01-01T00:00:00")
VIDEO = replace(ONE, youtube_id="video000001")
MISSING = AudioMissing(FindAudio("r1", lane="library.analyze"))


@pytest.mark.parametrize(
    ("shelf", "effect"),
    [
        ((ONE,), Wait(600.0, lane="library.failed:r1")),
        ((), DeleteAudio("r1", in_use=False)),
    ],
)
def test_a_missing_file_with_no_video_waits_ten_minutes_unless_it_left_the_shelf(
    shelf: tuple[Record, ...], effect: Effect
) -> None:
    start = State().put(LibraryState(shelf, analyzed=("r3",), analyzing="r1"))
    after = State().put(LibraryState(shelf, analyzed=("r3", "r1")))
    assert audio_missing(start, MISSING) == Outcome(after, effects=(effect,))


def test_a_missing_file_with_a_video_is_measured_by_the_stream_of_the_video() -> None:
    start = State().put(LibraryState((VIDEO,), analyzing="r1"))
    resolve = Resolve("youtube:video000001", lane="library.analyze")
    assert audio_missing(start, MISSING) == Outcome(start, effects=(resolve,))
    answer = Resolved(resolve, "https://a.example/s")
    analyze = AnalyzeTrack("r1", "https://a.example/s", 200.0, lane="library.analyze")
    assert resolved(start, answer) == Outcome(start, effects=(analyze,))


def test_a_missing_file_with_a_link_is_measured_by_the_stream_of_that_song() -> None:
    linked = replace(ONE, youtube_id="r1", link="https://example.com/one")
    start = State().put(LibraryState((linked,), analyzing="r1"))
    resolve = Resolve("youtube:https://example.com/one", lane="library.analyze")
    assert audio_missing(start, MISSING) == Outcome(start, effects=(resolve,))
    analyze = AnalyzeTrack("r1", "https://s", 200.0, lane="library.analyze")
    same = resolved(start, Resolved(resolve, "https://s", "r1"))
    assert same == Outcome(start, effects=(analyze,))
    failed = State().put(LibraryState((linked,), analyzed=("r1",)))
    again = Wait(600.0, lane="library.failed:r1")
    other = resolved(start, Resolved(resolve, "https://s", "other"))
    assert other == Outcome(failed, effects=(again,))
