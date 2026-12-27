from dataclasses import replace

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.forget import forget
from ritmelli.features.queue.state import Entry, QueueState, Waiting
from ritmelli.kernel import State

GONE = Entry("q1", "shelf:r1", "One")
KEPT = Entry("q2", "shelf:r2", "Two")
ONE = Track("shelf:r1", "One")


def test_the_entries_and_tracks_of_the_ref_leave_the_queue_order_and_history() -> None:
    queue = QueueState(
        items=(GONE, KEPT),
        shuffle=True,
        built_order=("q2", "q1"),
        history=(Track("shelf:r1", "One"), Track("shelf:r2", "Two")),
    )
    left = QueueState(
        items=(KEPT,),
        shuffle=True,
        built_order=("q2",),
        history=(Track("shelf:r2", "Two"),),
    )
    assert forget(State().put(queue), "shelf:r1") == State().put(left)


def test_a_live_link_leaves_the_queue_order_and_history_by_its_video() -> None:
    link = "youtube:https://www.youtube.com/live/abcdefghijk?si=deck"
    live = Entry("q1", link, "Live", video="abcdefghijk")
    queue = QueueState(
        items=(live, KEPT),
        shuffle=True,
        built_order=("q2", "q1"),
        history=(Track(link, "Live", video="abcdefghijk"), Track("shelf:r2", "Two")),
    )
    left = QueueState(
        items=(KEPT,),
        shuffle=True,
        built_order=("q2",),
        history=(Track("shelf:r2", "Two"),),
    )
    for entry in (live, KEPT, None):
        held = Waiting(ONE, 42.0, entry=entry)
        expected = Waiting(ONE, 42.0, entry=KEPT if entry == KEPT else None)
        start = State().put(replace(queue, waiting=held))
        assert forget(start, "youtube:abcdefghijk") == State().put(
            replace(left, waiting=expected)
        )


def test_a_ref_only_in_the_history_leaves_it_and_one_that_starts_as_it_stays() -> None:
    near = (Track("shelf:r10", "Ten"), Track("shelf:R1", "Other"))
    for items in ((), (KEPT, replace(KEPT, qid="q3", ref="shelf:r10"))):
        queue = QueueState(items=items, history=(ONE, *near, ONE))
        left = replace(queue, history=near)
        assert forget(State().put(queue), "shelf:r1") == State().put(left)
