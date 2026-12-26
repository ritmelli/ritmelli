from dataclasses import replace

import pytest

from ritmelli.audio.effects import LoadDeck, PrepareTransition
from ritmelli.features.library.state import LibraryState, Record, VideoLoudness
from ritmelli.features.queue.state import ChannelWanted, Entry, QueueState
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved

TWO = Record("r2", "Two", 200.0, "abcdefghijk", None, None, "2026-01-01", lufs=-9.0)
KEPT = (VideoLoudness("youtube:abcdefghijk", -11.0),)
FOUND = Resolved(Resolve("youtube:abcdefghijk", lane="transition.next"), "memory:two")
FINDING = TransitionState(stage="finding", qid="q2")
PLANNING = TransitionState(stage="planning", qid="q2")
QUEUE = QueueState(items=(Entry("q2", "youtube:abcdefghijk", "Two"),))


def prepared(stream: str, lufs: float | None) -> PrepareTransition:
    return PrepareTransition(LoadDeck(stream, 0.0, False, lufs), lane="transition.plan")


def test_a_downloaded_recommendation_keeps_its_waveform_for_the_handover() -> None:
    first = replace(QUEUE.items[0], similar=True)
    state = State().put(QueueState(items=(first,))).put(FINDING)
    found = Resolved(replace(FOUND.of, similar=True), "next.webm", "abcdefghijk")
    [effect] = resolved(state, found).effects
    assert isinstance(effect, PrepareTransition)
    assert effect.load.keep_waveform and effect.load.tag == first.ref


@pytest.mark.parametrize(
    ("library", "lufs"),
    [
        (LibraryState(), None),
        (LibraryState(shelf=(TWO,)), -9.0),
        (LibraryState(loudness=KEPT), -11.0),
    ],
)
def test_the_stream_found_prepares_the_next_track_with_its_loudness(
    library: LibraryState, lufs: float | None
) -> None:
    state = State().put(library).put(QUEUE).put(FINDING)
    assert resolved(state, FOUND) == Outcome(
        state.put(PLANNING),
        effects=(prepared("memory:two", lufs),),
        events=(ChannelWanted(),),
    )


def test_a_stream_found_too_late_or_for_another_entry_does_nothing() -> None:
    waiting = TransitionState(stage="waiting")
    again = QueueState(items=(replace(QUEUE.items[0], qid="q3"),))
    left = ((QueueState(), waiting), (QUEUE, waiting), (QUEUE, PLANNING))
    for queue, transition in (*left, (again, FINDING)):
        state = State().put(queue).put(transition)
        assert resolved(state, FOUND) == Outcome(state)
