from ritmelli.features.queue.ops.draw import draw
from ritmelli.features.queue.ops.place import place
from ritmelli.features.queue.ops.place_test import MOVED, MOVED_TOO, NEW, Q1, Q2, S3, S4
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State

LAST_OF_FOUR = 6


def test_the_built_order_passes_a_moved_one_only_when_the_draw_can_pass_it() -> None:
    _, seed = draw(LAST_OF_FOUR, 4)
    for items, built, after in (
        ((S4, Q2, Q1, S3, MOVED), "q4 q1 q2 q5 q3", "q4 q1 q2 q9 q5 q3"),
        ((Q2, Q1, MOVED, S3), "q1 q2 q5 q3", "q1 q2 q5 q9 q3"),
        ((MOVED, Q2, Q1, S3), "q1 q2 q5 q3", "q1 q2 q5 q9 q3"),
        ((S3, S4, Q1), "q1 q3 q4", "q1 q9 q3 q4"),
        (
            (Q1, Q2, MOVED, S3, S4, MOVED_TOO),
            "q3 q4 q1 q2 q5 q6",
            "q3 q4 q1 q2 q5 q9 q6",
        ),
        ((), "", "q9"),
    ):
        order, left = tuple(built.split()), tuple(after.split())
        start = QueueState(items, shuffle=True, built_order=order, seed=LAST_OF_FOUR)
        ahead = items[:3]
        placed = (*ahead, NEW, *items[3:])
        end = QueueState(placed, shuffle=True, built_order=left, seed=seed)
        assert place(State().put(start), NEW, False) == (State().put(end), len(ahead))
