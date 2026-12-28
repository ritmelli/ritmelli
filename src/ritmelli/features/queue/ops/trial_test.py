from dataclasses import replace

import pytest

from ritmelli.features.autoplay.ops.order_by_tempo_test import similar
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.enqueue import Enqueue
from ritmelli.features.queue.move import Move
from ritmelli.features.queue.ops.edit_history import TryingSimilar
from ritmelli.features.queue.ops.forget import forget
from ritmelli.features.queue.ops.keep_trying_history_test import SONG, recover, trial
from ritmelli.features.queue.ops.keep_trying_test import MINE, NEAR, OTHER, SIMILAR
from ritmelli.features.queue.remove import Remove
from ritmelli.features.queue.shuffle import Shuffle
from ritmelli.features.queue.skip import Skip
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.testing import run

PINNED = replace(SIMILAR, pinned=True)


def check_next(state: State, *expected: Entry) -> None:
    assert state[QueueState].items == expected
    track = run(state, Skip()).state[PlaybackState].track
    assert track and track.ref == expected[0].ref


@pytest.mark.parametrize("during", (True, False))
def test_shuffle_off_keeps_the_built_order_across_a_trial(during: bool) -> None:
    def unshuffle(state: State) -> State:
        off = run(state if during else recover(state), Shuffle(False)).state
        return recover(off) if during else off

    third = Entry("q3", "youtube:queued00003", "Third")
    queue = QueueState((PINNED, third, OTHER, MINE), (), True, ("q2", "q3", "q4", "q1"))
    tried = trial(queue)
    back = recover(tried)
    assert back[QueueState] == replace(queue, retrying=SONG.ref)
    off = run(tried if during else back, Shuffle(False)).state
    check_next(recover(off) if during else off, MINE, third, OTHER, PINNED)
    left = run(run(off, Move(MINE.qid, 1)).state, Remove(third.qid)).state
    check_next(recover(left) if during else left, MINE, OTHER, PINNED)
    free = similar("q0")
    tried = trial(QueueState((PINNED, free, NEAR), (), True, ("q0", "q1", "q5")))
    moved = run(tried if during else recover(tried), Move(NEAR.qid, 0)).state
    back = recover(moved) if during else moved
    assert back[QueueState].built_order == ("q1", "q5", "q0")
    check_next(run(back, Shuffle(False)).state, PINNED, NEAR, free)
    tried = trial(QueueState((PINNED, free, MINE), (), True, ("q2", "q0", "q1")))
    check_next(unshuffle(run(tried, Remove(MINE.qid)).state), PINNED, free)
    on = run(trial(QueueState((SIMILAR, MINE, OTHER))), Shuffle(True)).state
    check_next(unshuffle(on), MINE, OTHER, SIMILAR)
    on = run(trial(QueueState((SIMILAR, MINE, NEAR))), Shuffle(True)).state
    check_next(unshuffle(run(on, Remove(NEAR.qid)).state), MINE, SIMILAR)
    on = run(trial(QueueState((PINNED, MINE))), Shuffle(True)).state
    assert recover(on)[QueueState].built_order == ("q1", "q2")
    a = replace(similar("A", "Beta"), pinned=True)
    g, e = similar("G", "Beta"), similar("E", "Alpha")
    c = replace(similar("C", "Alpha"), pinned=True)
    shuffled = QueueState((c, g, a, e), (), True, ("A", "G", "C", "E"))
    back = unshuffle(trial(shuffled))
    assert back[QueueState].items == (a, g, c, e)
    check_next(run(back, Remove(a.qid)).state, g, c, e)
    tried = trial(QueueState((similar("C", "Alpha"), g, e), (), True, ("E", "C", "G")))
    assert run(tried, Shuffle(False)).state[QueueState].items == (g, e)


def test_moving_to_the_top_changes_recovery_even_with_one_visible_entry() -> None:
    alone = trial(QueueState((SIMILAR, MINE)))
    first = run(alone, Move(MINE.qid, 0)).state
    assert first[QueueState].waiting != alone[QueueState].waiting
    assert run(first, Move(MINE.qid, 0)).state == first
    check_next(recover(first), MINE, SIMILAR)
    tried = trial(QueueState((SIMILAR, MINE, replace(NEAR, pinned=False))))
    check_next(recover(run(tried, Move(NEAR.qid, 0)).state), NEAR, SIMILAR, MINE)


@pytest.mark.parametrize("first", (True, False))
def test_recovery_keeps_new_choices_and_excludes_removed_entries(first: bool) -> None:
    tried = trial(QueueState((SIMILAR, MINE, OTHER), next_qid=6))
    removed = run(tried, Remove(MINE.qid)).state
    enqueue = Enqueue(youtube_id=MINE.ref.removeprefix("youtube:"), next=first)
    added = run(removed, enqueue).state
    new = added[QueueState].items[0 if first else -1]
    assert new.qid == "q6"
    empty = trial(QueueState((SIMILAR,), next_qid=6))
    queued = run(empty, enqueue).state
    gone = run(queued, Remove(queued[QueueState].items[0].qid)).state
    assert gone[QueueState] == replace(empty[QueueState], next_qid=7)
    back = recover(added)
    check_next(back, *((new, SIMILAR, OTHER) if first else (SIMILAR, OTHER, new)))
    remove = Remove(OTHER.qid)
    for left in (recover(run(added, remove).state), run(back, remove).state):
        check_next(left, *((new, SIMILAR) if first else (SIMILAR, new)))
    record = Record(
        "r1",
        "Similar",
        200.0,
        SIMILAR.ref.removeprefix("youtube:"),
        None,
        None,
        "2000-01-01T00:00:00",
    )
    pending = replace(SIMILAR, qid="q0")
    shelf = trial(QueueState((pending,), next_qid=1)).put(LibraryState(shelf=(record,)))
    added = run(shelf, Enqueue(youtube_id="queued00001", next=first))
    assert added.result
    remove = Remove(added.result.qid)
    deleted = forget(added.state.put(LibraryState(shelf=())), SIMILAR.ref)
    deleted_first = run(deleted, remove).state[QueueState]
    removed_first = forget(run(added.state, remove).state, SIMILAR.ref)[QueueState]
    for left in (deleted_first, removed_first):
        assert (left.items, left.built_order) == ((), ())
        assert isinstance(left.waiting, TryingSimilar)
        assert (
            not left.waiting.entry and not left.waiting.ahead and not left.waiting.built
        )


def test_play_next_takes_priority_over_a_pinned_trial() -> None:
    tried = trial(QueueState((PINNED, MINE), (), True, ("q2", "q1"), next_qid=6))
    video = OTHER.ref.removeprefix("youtube:")
    added = run(tried, Enqueue(youtube_id=video, next=True))
    assert added.result and added.result.position == 1
    assert recover(added.state)[QueueState].built_order == ("q6", "q2", "q1")
    back = recover(forget(added.state, MINE.ref))
    check_next(back, added.state[QueueState].items[0], PINNED)
    assert back[QueueState].built_order == ("q6", "q1")
    last = run(tried, Enqueue(youtube_id=video)).state
    assert recover(last)[QueueState].built_order == ("q2", "q1", "q6")
    check_next(recover(forget(last, MINE.ref)), PINNED, last[QueueState].items[0])
    gone = run(forget(tried, SIMILAR.ref), Enqueue(youtube_id=video)).state
    assert recover(gone)[QueueState].built_order == ("q2", "q6")
