from ritmelli.features.queue.ops.place import place
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State

Q1 = Entry("q1", "mock:one", "One")
Q2 = Entry("q2", "mock:two", "Two")
S3 = Entry("q3", "mock:three", "Three", similar=True)
S4 = Entry("q4", "mock:four", "Four", similar=True)
MOVED = Entry("q5", "mock:five", "Five", similar=True, pinned=True)
MOVED_TOO = Entry("q6", "mock:six", "Six", similar=True, pinned=True)
NEW = Entry("q9", "mock:nine", "Nine")


def test_the_entry_goes_after_the_last_chosen_and_the_ones_moved_behind_it() -> None:
    for before, after in (
        ((Q1, S3, Q2, MOVED), ()),
        ((MOVED, MOVED_TOO), (S3, S4)),
        ((Q1,), (S3, MOVED)),
        ((), (S3, S4)),
    ):
        start = State().put(QueueState(items=(*before, *after), seed=3))
        left = State().put(QueueState(items=(*before, NEW, *after), seed=3))
        assert place(start, NEW, False) == (left, len(before))


def test_next_puts_it_first_in_the_queue_and_in_the_built_order_with_no_draw() -> None:
    shuffled = QueueState(
        items=(Q2, Q1, S3), shuffle=True, built_order=("q1", "q2", "q3"), seed=3
    )
    assert place(State().put(shuffled), NEW, True) == (
        State().put(
            QueueState(
                items=(NEW, Q2, Q1, S3),
                shuffle=True,
                built_order=("q9", "q1", "q2", "q3"),
                seed=3,
            )
        ),
        0,
    )


def test_shuffle_draws_the_place_and_the_built_order_puts_it_after_the_last() -> None:
    shuffled = QueueState(
        items=(S4, Q2, Q1, S3, MOVED),
        shuffle=True,
        built_order=("q4", "q1", "q2", "q5", "q3"),
        seed=6,
    )
    assert place(State().put(shuffled), NEW, False) == (
        State().put(
            QueueState(
                items=(S4, Q2, Q1, NEW, S3, MOVED),
                shuffle=True,
                built_order=("q4", "q1", "q2", "q5", "q9", "q3"),
                seed=7491386211428109751,
            )
        ),
        3,
    )
