from dataclasses import replace

import pytest

from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.on_track_analyzed import track_analyzed
from ritmelli.features.library.state import LibraryState, Record, Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.analysis.effects import AnalyzeTrack, TrackAnalyzed
from ritmelli.storage.effects import DeleteAudio, FindAudio, SaveShelf, SaveTempos

ONE = Record("r1", "One", 200.0, None, None, None, "2000-01-01T00:00:00", lufs=-14.2)
TWO = Record("r2", "Two", 180.0, None, None, None, "2000-01-01T00:00:00")
ANALYZE = AnalyzeTrack("r1", "memory:shelf:r1", lane="library.analyze")
ANALYZING = LibraryState(shelf=(ONE, TWO), analyzed=("r3",), analyzing="r1")
DECK = PlaybackState(Track("shelf:r2", "Two"), "playing")
ON_AIR = State().put(DECK).put(QueueState()).put(TransitionState())


@pytest.mark.parametrize(
    ("answer", "measured"),
    [
        (
            TrackAnalyzed(ANALYZE, -9.5, 98.0, 100.0),
            replace(ONE, lufs=-9.5, tempo=Tempo(98.0, 100.0)),
        ),
        (
            TrackAnalyzed(ANALYZE, None, None, 100.0),
            replace(ONE, tempo=Tempo(None, 100.0)),
        ),
    ],
)
def test_the_answer_goes_to_the_record_asked_with_another_one_on_the_deck(
    answer: TrackAnalyzed, measured: Record
) -> None:
    queued = Entry("q1", "shelf:r1", "One")
    start = ON_AIR.put(ANALYZING).put(QueueState(items=(queued,)))
    shelf = (measured, TWO)
    done = replace(ANALYZING, shelf=shelf, analyzed=("r3", "r1"), analyzing=None)
    queue = QueueState(items=(replace(queued, tempo=measured.tempo),))
    assert track_analyzed(start, answer) == Outcome(
        start.put(done).put(queue), effects=(SaveShelf(shelf),)
    )


@pytest.mark.parametrize(
    ("left", "autoplay"),
    [(180.0, AutoplayState()), (30.0, AutoplayState(settled=True, counted="shelf:r2"))],
)
def test_the_record_on_the_deck_listened_or_settled_meanwhile_is_asked_next(
    left: float, autoplay: AutoplayState
) -> None:
    listened = replace(ANALYZING, listen_ref="shelf:r2", listen_left=left)
    start = ON_AIR.put(listened).put(autoplay)
    measured = replace(ONE, lufs=-9.5, tempo=Tempo(98.0, 100.0))
    asked = replace(
        listened, shelf=(measured, TWO), analyzed=("r3", "r1"), analyzing="r2"
    )
    find = FindAudio("r2", lane="library.analyze")
    assert track_analyzed(start, TrackAnalyzed(ANALYZE, -9.5, 98.0, 100.0)) == Outcome(
        start.put(asked), effects=(SaveShelf((measured, TWO)), find)
    )


def test_an_answer_for_a_record_that_left_the_shelf_deletes_its_file() -> None:
    link = replace(ANALYZE, record="1234567890")
    row = VideoTempo("youtube:1234567890", Tempo(98.0, 100.0))
    left = replace(ANALYZING, shelf=(TWO,), listen_ref="shelf:r2", listen_left=180.0)
    start = ON_AIR.put(left)
    done = replace(left, analyzed=("r3", link.record), analyzing="r2")
    find = FindAudio("r2", lane="library.analyze")
    gone = (DeleteAudio(link.record, in_use=False), find, SaveTempos((row,)))
    assert track_analyzed(start, TrackAnalyzed(link, -9.5, 98.0, 100.0)) == Outcome(
        start.put(done).put(AutoplayState(analyzed=(row,))), effects=gone
    )
    idle = start.put(PlaybackState())
    no_video = VideoTempo("youtube:r1", row.tempo)
    ended = replace(left, analyzed=("r3", "r1"), analyzing=None)
    assert track_analyzed(idle, TrackAnalyzed(ANALYZE, -9.5, 98.0, 100.0)) == Outcome(
        idle.put(ended).put(AutoplayState(analyzed=(no_video,))),
        effects=(DeleteAudio("r1", in_use=False), SaveTempos((no_video,))),
    )


def test_the_tempo_of_the_record_on_the_deck_orders_the_similar_entries() -> None:
    fast = Entry("q1", "youtube:fast0000001", "Fast", 200.0, similar=True)
    near = Entry("q2", "youtube:near0000001", "Near", 200.0, similar=True)
    tempos = (VideoTempo(near.ref, Tempo(121.0, 121.0)),)
    analyzing = LibraryState(shelf=(ONE, TWO), analyzing="r2")
    start = ON_AIR.put(analyzing).put(AutoplayState(analyzed=tempos))
    start = start.put(QueueState(items=(fast, near)))
    measured = (ONE, replace(TWO, tempo=Tempo(118.0, 120.0)))
    done = LibraryState(shelf=measured, analyzed=("r2",))
    deck = PlaybackState(Track("shelf:r2", "Two", tempo=measured[1].tempo), "playing")
    items = (replace(near, tempo=tempos[0].tempo), fast)
    asked = AnalyzeTrack("r2", "memory:shelf:r2", lane="library.analyze")
    assert track_analyzed(start, TrackAnalyzed(asked, None, 118.0, 120.0)) == Outcome(
        start.put(done).put(QueueState(items=items)).put(deck),
        effects=(SaveShelf(measured),),
        events=(NextChanged(),),
    )
