from dataclasses import replace

from ritmelli.features.queue.ops.draw import draw
from ritmelli.features.queue.ops.place_chosen import place_chosen
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State

Q1 = Entry("q1", "mock:one", "One")
Q2 = Entry("q2", "mock:two", "Two")
OTHER = Entry("q4", "youtube:bbbbbbbbbbb", "Other", similar=True)
COPY = Entry("q3", "youtube:aaaaaaaaaaa", "Song", similar=True)
MOVED = replace(COPY, pinned=True)
SONG = Entry("", COPY.ref, "Song", job=COPY.ref)
CHOSEN = replace(SONG, qid="q3")


def placed(*items: Entry, first: bool = False) -> tuple[tuple[Entry, ...], int]:
    state, at = place_chosen(State().put(QueueState(items)), SONG, first)
    assert state == State().put(QueueState(state[QueueState].items))
    return state[QueueState].items, at


def test_the_song_keeps_the_place_of_a_copy_moved_ahead_of_a_chosen_one() -> None:
    assert placed(Q1, MOVED, Q2, OTHER) == ((Q1, CHOSEN, Q2, OTHER), 1)


def test_the_song_goes_after_the_chosen_ones_when_its_copy_is_behind_them() -> None:
    assert placed(Q1, OTHER, COPY) == ((Q1, CHOSEN, OTHER), 1)


def test_the_song_that_goes_next_leaves_the_place_of_its_copy() -> None:
    assert placed(Q1, MOVED, Q2, first=True) == ((CHOSEN, Q1, Q2), 0)


def test_with_shuffle_the_song_is_drawn_and_is_once_in_the_built_order() -> None:
    queue = QueueState((Q1, COPY, OTHER), shuffle=True, built_order=("q1", "q3", "q4"))
    after = replace(queue, items=(CHOSEN, Q1, OTHER), seed=draw(0, 2)[1])
    start = State().put(queue)
    assert place_chosen(start, SONG, False) == (State().put(after), 0)


def test_the_same_song_chosen_before_stays_and_the_new_one_gets_its_own_qid() -> None:
    queue = QueueState((CHOSEN, OTHER), next_qid=5)
    after = QueueState((CHOSEN, replace(SONG, qid="q5"), OTHER), next_qid=6)
    assert place_chosen(State().put(queue), SONG, False) == (State().put(after), 1)
