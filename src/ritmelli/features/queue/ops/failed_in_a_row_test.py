import pytest

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.failed_in_a_row import failed_in_a_row
from ritmelli.features.queue.ops.retire_test import ONE, SHELF, VIDEO
from ritmelli.features.queue.state import Entry, QueueState

LIVE = "youtube:https://www.youtube.com/live/abcdefghijk"
PLAYED = ("youtube:failed00001", VIDEO, "youtube:failed00002", "youtube:failed00003")


@pytest.mark.parametrize(
    ("history", "items", "row"),
    [
        ((), (), 4),
        ((ONE,), (), 2),
        ((), (Entry("q1", LIVE, "Went back", video="abcdefghijk"),), 2),
    ],
)
def test_the_row_ends_at_the_last_video_that_the_history_or_the_queue_holds(
    history: tuple[Track, ...], items: tuple[Entry, ...], row: int
) -> None:
    queue = QueueState(items=items, history=history, played=PLAYED)
    assert failed_in_a_row(SHELF.put(queue)) == row
