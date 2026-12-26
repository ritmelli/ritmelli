import pytest

from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.waits_for_similar import ends_wait, waits_for_similar
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State

ONE = Track("mock:one", "One")
LEFT = QueueState(history=(ONE,), next_qid=3)


@pytest.mark.parametrize(
    ("deck", "stopped_empty", "waits"),
    [
        (PlaybackState(ONE, "ended"), False, True),
        (PlaybackState(), True, True),
        (PlaybackState(), False, False),
        (PlaybackState(ONE, "playing"), False, False),
    ],
)
def test_the_first_similar_plays_after_an_end_or_a_skip_with_an_empty_queue(
    deck: PlaybackState, stopped_empty: bool, waits: bool
) -> None:
    queue = QueueState(history=(ONE,), next_qid=3, stopped_empty=stopped_empty)
    state = State().put(deck).put(queue)
    assert waits_for_similar(state) is waits
    assert ends_wait(state) == State().put(deck).put(LEFT)
