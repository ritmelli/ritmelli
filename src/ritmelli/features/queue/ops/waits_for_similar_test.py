from dataclasses import replace

import pytest

from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.waits_for_similar import ends_wait, waits_for_similar
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Message, State

ONE = Track("mock:one", "One")
FAILED = Message("queue.play_failed", {"title": "Two"}, "Could not play Two.")
LEFT = QueueState(
    items=(Entry("q2", "mock:two", "Two"),),
    history=(ONE,),
    shuffle=True,
    built_order=("q2",),
    played=("youtube:aaaaaaaaaaa",),
    next_qid=3,
    seed=5,
    retrying="youtube:aaaaaaaaaaa",
    retries=1,
)


@pytest.mark.parametrize(
    ("deck", "stopped_empty", "waits"),
    [
        (PlaybackState(ONE, "ended"), False, True),
        (PlaybackState(), True, True),
        (PlaybackState(error=FAILED), True, True),
        (PlaybackState(error=FAILED), False, False),
        (PlaybackState(), False, False),
        (PlaybackState(ONE, "playing"), False, False),
    ],
)
def test_the_first_similar_plays_after_an_end_or_a_skip_with_an_empty_queue(
    deck: PlaybackState, stopped_empty: bool, waits: bool
) -> None:
    state = State().put(deck).put(replace(LEFT, stopped_empty=stopped_empty))
    assert waits_for_similar(state) is waits
    assert ends_wait(state) == State().put(deck).put(LEFT)
