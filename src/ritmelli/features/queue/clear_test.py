from ritmelli.features.autoplay.state import AutoplayState, SimilarAsked
from ritmelli.features.queue.clear import Clear
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome, State
from ritmelli.testing import run

ONE = Entry("q1", "mock:one", "One")
TWO = Entry("q2", "mock:two", "Aa - Bb", similar=True)
THREE = Entry("q3", "mock:three", "Cc - Dd", similar=True)


def test_the_queue_and_the_built_order_empty_and_a_similar_entry_stays_out() -> None:
    queue = QueueState(items=(TWO,), built_order=("q2",))
    refused = AutoplayState(refused=("mock:two",), left_out_songs=("aa bb",))
    assert run(queue, Clear()) == Outcome(
        State().put(QueueState()).put(refused), events=(SimilarAsked(), NextChanged())
    )


def test_keep_similar_takes_out_the_chosen_entry_and_refuses_no_similar_one() -> None:
    order = ("q3", "q1", "q2")
    queue = QueueState(items=(ONE, TWO, THREE), shuffle=True, built_order=order)
    left = QueueState(items=(TWO, THREE), shuffle=True, built_order=("q3", "q2"))
    assert run(queue, Clear(keep_similar=True)) == Outcome(
        State().put(left), events=(SimilarAsked(), NextChanged())
    )


def test_a_similar_entry_kept_first_leaves_the_next_track_as_it_was() -> None:
    queue = QueueState(items=(THREE, ONE, TWO))
    left = State().put(QueueState(items=(THREE, TWO)))
    assert run(queue, Clear(keep_similar=True)) == Outcome(
        left, events=(SimilarAsked(),)
    )
