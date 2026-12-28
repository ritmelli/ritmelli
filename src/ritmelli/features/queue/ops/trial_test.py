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


def _next(state: State, expected: Entry) -> None:
    assert state[QueueState].items[0] == expected
    track = run(state, Skip()).state[PlaybackState].track
    assert track and track.ref == expected.ref


def test_shuffle_off_during_or_after_a_trial_uses_the_built_order() -> None:
    queue = QueueState((SIMILAR, MINE), shuffle=True, built_order=("q2", "q1"))
    tried = trial(queue)
    back = recover(tried)
    assert back[QueueState].items == queue.items
    assert back[QueueState].built_order == queue.built_order
    _next(run(back, Shuffle(False)).state, MINE)
    _next(recover(run(tried, Shuffle(False)).state), MINE)


def test_a_recommendation_moved_to_the_top_during_a_trial_plays_next() -> None:
    tried = trial(QueueState((SIMILAR, MINE, replace(NEAR, pinned=False))))
    moved = run(tried, Move(NEAR.qid, 0)).state
    _next(recover(moved), NEAR)


@pytest.mark.parametrize("first", (True, False))
def test_recovery_keeps_new_choices_and_excludes_removed_entries(first: bool) -> None:
    queue = QueueState((SIMILAR, MINE, OTHER), next_qid=6)
    removed = run(trial(queue), Remove(MINE.qid)).state
    video = MINE.ref.removeprefix("youtube:")
    added = run(removed, Enqueue(youtube_id=video, next=first))
    expected = ("q6", "q1", "q4") if first else ("q1", "q4", "q6")
    assert tuple(e.qid for e in recover(added.state)[QueueState].items) == expected


def test_play_next_takes_priority_over_a_pinned_trial() -> None:
    pinned = replace(SIMILAR, pinned=True)
    queue = QueueState((pinned, MINE), (), True, ("q1", "q2"), next_qid=6)
    tried = trial(queue)
    video = OTHER.ref.removeprefix("youtube:")
    added = run(tried, Enqueue(youtube_id=video, next=True))
    assert added.result and added.result.position == 1
    back = recover(forget(added.state, MINE.ref))
    _next(back, added.state[QueueState].items[0])
    assert back[QueueState].built_order == ("q6", "q1")
    last = run(tried, Enqueue(youtube_id=video)).state
    _next(recover(forget(last, MINE.ref)), pinned)
