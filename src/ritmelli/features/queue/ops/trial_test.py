from dataclasses import replace

import pytest

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.enqueue import Enqueue
from ritmelli.features.queue.move import Move
from ritmelli.features.queue.ops.forget import forget
from ritmelli.features.queue.ops.keep_trying_history_test import recover, trial
from ritmelli.features.queue.ops.keep_trying_test import MINE, NEAR, OTHER, SIMILAR
from ritmelli.features.queue.remove import Remove
from ritmelli.features.queue.shuffle import Shuffle
from ritmelli.features.queue.skip import Skip
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.testing import run


def check_next(state: State, expected: Entry) -> None:
    assert state[QueueState].items[0] == expected
    track = run(state, Skip()).state[PlaybackState].track
    assert track and track.ref == expected.ref


def _pin_first(*choices: Entry) -> QueueState:
    shuffled = run(QueueState((*choices, SIMILAR), next_qid=6), Shuffle(True))
    return run(shuffled.state, Move(SIMILAR.qid, 0)).state[QueueState]


@pytest.mark.parametrize("during", (True, False))
def test_shuffle_off_keeps_the_built_order_across_a_trial(during: bool) -> None:
    queue = _pin_first(MINE, Entry("q3", "youtube:queued00003", "Third"), OTHER)
    tried = trial(queue)
    back = recover(tried)
    assert back[QueueState].items == queue.items
    assert back[QueueState].built_order == queue.built_order
    off = run(tried if during else back, Shuffle(False)).state
    check_next(recover(off) if during else off, MINE)
    moved = run(off, Move("q2", 1)).state
    left = run(moved, Remove("q3")).state
    final = recover(left) if during else left
    assert final[QueueState].items == (MINE, OTHER, queue.items[0])
    check_next(final, MINE)


def test_moving_to_the_top_counts_even_with_only_one_entry_visible() -> None:
    alone = trial(QueueState((SIMILAR, MINE)))
    first = run(alone, Move(MINE.qid, 0)).state
    assert first[QueueState].waiting != alone[QueueState].waiting
    assert run(first, Move(MINE.qid, 0)).state == first
    check_next(recover(first), MINE)
    tried = trial(QueueState((SIMILAR, MINE, replace(NEAR, pinned=False))))
    moved = run(tried, Move(NEAR.qid, 0)).state
    check_next(recover(moved), NEAR)


@pytest.mark.parametrize("first", (True, False))
def test_recovery_keeps_new_choices_and_excludes_removed_entries(first: bool) -> None:
    queue = QueueState((SIMILAR, MINE, OTHER), next_qid=6)
    removed = run(trial(queue), Remove(MINE.qid)).state
    video = MINE.ref.removeprefix("youtube:")
    added = run(removed, Enqueue(youtube_id=video, next=first))
    expected = ("q6", "q1", "q4") if first else ("q1", "q4", "q6")
    assert tuple(e.qid for e in recover(added.state)[QueueState].items) == expected


def test_play_next_takes_priority_over_a_pinned_trial() -> None:
    tried = trial(_pin_first(MINE))
    video = OTHER.ref.removeprefix("youtube:")
    added = run(tried, Enqueue(youtube_id=video, next=True))
    assert added.result and added.result.position == 1
    assert recover(added.state)[QueueState].built_order == ("q6", "q2", "q1")
    back = recover(forget(added.state, MINE.ref))
    check_next(back, added.state[QueueState].items[0])
    assert back[QueueState].built_order == ("q6", "q1")
    last = run(tried, Enqueue(youtube_id=video)).state
    check_next(recover(forget(last, MINE.ref)), replace(SIMILAR, pinned=True))
