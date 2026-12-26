from ritmelli.features.queue.ops.draw import draw
from ritmelli.features.queue.ops.place import place
from ritmelli.features.queue.ops.place_test import MOVED, NEW, Q1, Q2, S3, S4
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State

LAST_OF_FOUR = 6
Q20 = Entry("q20", "mock:twenty", "Twenty")
S10 = Entry("q10", "mock:ten", "Ten", similar=True)
MOVED_30 = Entry("q30", "mock:thirty", "Thirty", similar=True, pinned=True)


def test_the_built_order_keeps_behind_a_moved_one_only_what_the_queue_does() -> None:
    _, seed = draw(LAST_OF_FOUR, 4)
    for items, built, after in (
        ((S4, Q2, Q1, S3, MOVED), "q4 q1 q2 q5 q3", "q4 q1 q2 q9 q5 q3"),
        ((Q2, Q1, MOVED, S3), "q1 q2 q5 q3", "q1 q2 q5 q9 q3"),
        ((MOVED, Q2, Q1, S3), "q1 q2 q5 q3", "q1 q2 q5 q9 q3"),
        ((S3, S4, Q1), "q1 q3 q4", "q1 q9 q3 q4"),
        ((Q1, Q20, MOVED_30, S3, S10), "q3 q10 q1 q20 q30", "q3 q10 q1 q20 q30 q9"),
        ((), "", "q9"),
    ):
        order, left = tuple(built.split()), tuple(after.split())
        start = QueueState(items, shuffle=True, built_order=order, seed=LAST_OF_FOUR)
        ahead = items[:3]
        placed = (*ahead, NEW, *items[3:])
        end = QueueState(placed, shuffle=True, built_order=left, seed=seed)
        assert place(State().put(start), NEW, False) == (State().put(end), len(ahead))
