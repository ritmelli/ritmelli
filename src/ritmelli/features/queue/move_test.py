from dataclasses import replace

from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.queue.move import Move
from ritmelli.features.queue.ops.forget import forget
from ritmelli.features.queue.ops.keep_trying_history_test import recover, trial
from ritmelli.features.queue.ops.keep_trying_test import MINE, NEAR, OTHER, SIMILAR
from ritmelli.features.queue.ops.trial_test import check_next
from ritmelli.features.queue.remove import Remove
from ritmelli.features.queue.shuffle import Shuffle
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.testing import run, sent

CHANGED = (NextChanged(), TempoAsked())
Q1 = Entry("q1", "mock:one", "One")
Q2 = Entry("q2", "mock:two", "Two")
S3 = Entry("q3", "mock:three", "Three", similar=True)
QUEUE = QueueState(items=(Q1, Q2, S3), shuffle=True, built_order=("q2", "q1", "q3"))


def test_the_example_moves_its_entry_to_the_top_and_the_built_order_stays() -> None:
    example = sent(Move)
    start = replace(QUEUE, items=(Q2, Q1, S3))
    assert run(start, example) == Outcome(State().put(QUEUE), events=CHANGED)
    original = (SIMILAR, NEAR, OTHER)
    tried = trial(QueueState(original, shuffle=True, built_order=("q1", "q5", "q4")))
    first = run(tried, Move(OTHER.qid, 0)).state
    assert recover(first)[QueueState].items == (OTHER, SIMILAR, NEAR)
    assert recover(run(first, Shuffle(False)).state)[QueueState].items == original
    off = run(tried, Shuffle(False)).state
    again = recover(run(off, Shuffle(True)).state)
    assert again[QueueState].items == (OTHER, SIMILAR, NEAR)
    assert run(again, Shuffle(False)).state[QueueState].items == original
    gone = forget(off, SIMILAR.ref)
    assert recover(run(gone, Shuffle(True)).state)[QueueState].items == (OTHER, NEAR)
    on = run(trial(QueueState((SIMILAR, MINE, OTHER))), Shuffle(True)).state
    check_next(recover(run(on, Shuffle(False)).state), MINE, OTHER, SIMILAR)
    check_next(run(recover(on), Shuffle(False)).state, MINE, OTHER, SIMILAR)
    on = run(trial(QueueState((SIMILAR, MINE, NEAR))), Shuffle(True)).state
    left = run(on, Remove(NEAR.qid)).state
    check_next(recover(run(left, Shuffle(False)).state), MINE, SIMILAR)
    check_next(run(recover(left), Shuffle(False)).state, MINE, SIMILAR)
    pinned = trial(QueueState((replace(SIMILAR, pinned=True), MINE)))
    saved = recover(run(pinned, Shuffle(True)).state)[QueueState]
    assert saved.built_order == ("q1", "q2")
    last = run(first, Move(OTHER.qid, 1)).state
    assert recover(last)[QueueState].items == original


def test_a_place_past_either_end_is_that_end_and_a_similar_entry_gets_pinned() -> None:
    assert run(QUEUE, Move("q3", -1)) == Outcome(
        State().put(replace(QUEUE, items=(replace(S3, pinned=True), Q1, Q2))),
        events=CHANGED,
    )
    assert run(QUEUE, Move("q1", 2**63)) == Outcome(
        State().put(replace(QUEUE, items=(Q2, S3, Q1))), events=CHANGED
    )


def test_an_entry_that_already_left_refuses_and_changes_nothing() -> None:
    start = State().put(replace(QUEUE, items=(Q1, S3)))
    assert run(start, Move("q2", 0)) == Outcome(start, rejected=Rejected("queue.gone"))
