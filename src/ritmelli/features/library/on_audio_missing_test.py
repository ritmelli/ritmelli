from dataclasses import replace

import pytest

from ritmelli.features.library.on_audio_missing import audio_missing
from ritmelli.features.library.on_resolved import resolved
from ritmelli.features.library.ops.tuning import FAILED_AGAIN_AFTER
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.queue.ops.track_video_test import GOT, LINKED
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


def test_analysis_of_a_missing_file_uses_its_link_and_never_its_storage_id() -> None:
    library = LibraryState((LINKED,), analyzing=LINKED.id)
    missing = AudioMissing(FindAudio(LINKED.id, lane="library.analyze"))
    linked = State().put(replace(library, downloads=(GOT,)))
    resolve = Resolve(GOT.id, lane="library.analyze")
    assert audio_missing(linked, missing) == Outcome(linked, effects=(resolve,))
    retry = (Wait(FAILED_AGAIN_AFTER, lane="library.failed:r3"),)
    assert resolved(linked, Resolved(resolve, "b", "1234567891")).effects == retry
    assert audio_missing(State().put(library), missing).effects == retry
