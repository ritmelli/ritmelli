from dataclasses import replace

from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.queue.ops.draw import draw
from ritmelli.features.queue.ops.place_chosen import place_chosen
from ritmelli.features.queue.ops.place_test import Q1, Q2
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State

OTHER = Entry("q4", "youtube:bbbbbbbbbbb", "Other", similar=True)
COPY = Entry("q3", "youtube:aaaaaaaaaaa", "Song", 180.0, "Artist", similar=True)
MOVED = replace(COPY, pinned=True)
SONG = Entry("", COPY.ref, "Mine", 181.0, "Channel", job=COPY.ref)
CHOSEN = replace(SONG, qid="q3")
SHELF = LibraryState((Record("r1", "Mine", 181.0, "a" * 11, None, "Channel", ""),))


def placed(
    *items: Entry, song: Entry = SONG, first: bool = False
) -> tuple[tuple[Entry, ...], int]:
    start = State().put(SHELF)
    state, at = place_chosen(start.put(QueueState(items)), song, first)
    assert state == start.put(QueueState(state[QueueState].items))
    return state[QueueState].items, at


def test_a_bare_link_keeps_the_place_and_the_details_of_a_copy_moved_ahead() -> None:
    link = Entry("", COPY.ref, "https://youtu.be/aaaaaaaaaaa", job=COPY.ref)
    named = replace(link, qid="q3", title="Song", duration=180.0, channel="Artist")
    assert placed(Q1, MOVED, Q2, OTHER, song=link) == ((Q1, named, Q2, OTHER), 1)


def test_a_record_goes_after_the_chosen_ones_in_place_of_its_copy_behind_them() -> None:
    record, copy = replace(SONG, ref="shelf:r1"), replace(COPY, ref="shelf:r1")
    left = (Q1, replace(record, qid="q3"), OTHER)
    assert placed(Q1, OTHER, copy, song=record) == (left, 1)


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
