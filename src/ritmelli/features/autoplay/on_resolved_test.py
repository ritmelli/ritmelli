import pytest

from ritmelli.features.autoplay.on_resolved import resolved
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.analysis.effects import AnalyzeTrack
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import Resolve, Resolved

VIDEO = "youtube:deck0000001"
LANE = "autoplay.tempo"
STREAM = "https://a.example/s"
DECK = State().put(PlaybackState(Track(VIDEO, "Deck", 240.0), "playing"))
FIRST = Entry("q1", "youtube:first000001", "First", 200.0)
LATER = Entry("q2", "youtube:later000001", "Later", 210.0)
IDLE = AutoplayState(settled=True)
ASKED = AutoplayState(analyzing=VIDEO, analyzing_duration=240.0, settled=True)


@pytest.mark.parametrize(
    ("items", "kept", "given", "duration"),
    [
        ((), 200.0, 213.0, 200.0),
        ((FIRST, LATER), 200.0, None, 200.0),
        ((), None, 213.0, 213.0),
        ((), None, None, None),
    ],
)
def test_the_stream_is_analyzed_with_the_duration_kept_or_else_the_one_resolved(
    items: tuple[Entry, ...],
    kept: float | None,
    given: float | None,
    duration: float | None,
) -> None:
    measuring = AutoplayState(analyzing=FIRST.ref, analyzing_duration=kept)
    start = DECK.put(QueueState(items=items)).put(measuring)
    found = Resolved(Resolve(FIRST.ref, lane=LANE), STREAM, duration=given)
    analyze = AnalyzeTrack(FIRST.ref, STREAM, duration, lane=LANE)
    assert resolved(start, found) == Outcome(start, effects=(analyze,))


@pytest.mark.parametrize(
    ("transition", "measuring", "effect"),
    [
        (TransitionState(stage="planning"), ASKED, Wait(1.0, lane=LANE)),
        (TransitionState(), IDLE, Resolve(VIDEO, lane=LANE)),
    ],
)
def test_no_analysis_while_planning_or_for_a_stream_no_longer_in_flight(
    transition: TransitionState,
    measuring: AutoplayState,
    effect: Wait | Resolve,
) -> None:
    start = DECK.put(measuring).put(transition)
    found = Resolved(Resolve(VIDEO, lane=LANE), STREAM)
    assert resolved(start, found) == Outcome(start.put(ASKED), effects=(effect,))
