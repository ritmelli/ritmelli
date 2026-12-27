from dataclasses import replace

import pytest

from ritmelli.features.queue.enqueue import Enqueue
from ritmelli.features.queue.ops.keep_trying import keep_trying
from ritmelli.features.queue.ops.keep_trying_test import (
    DOWN,
    LOADING,
    MINE,
    OTHER,
    RETRYING,
    SIMILAR,
)
from ritmelli.features.queue.remove import Remove
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State
from ritmelli.testing import run


@pytest.mark.parametrize(
    ("first", "expected"),
    (
        (True, ("q6", SIMILAR.qid, OTHER.qid)),
        (False, (SIMILAR.qid, OTHER.qid, "q6")),
    ),
)
def test_a_failed_trial_keeps_new_choices_and_leaves_removed_entries_out(
    first: bool, expected: tuple[str, ...]
) -> None:
    queue = replace(RETRYING, items=(SIMILAR, MINE, OTHER), next_qid=6)
    tried = keep_trying(State().put(LOADING).put(queue), DOWN)
    assert tried is not None
    removed = run(tried.state, Remove(MINE.qid)).state
    video = MINE.ref.removeprefix("youtube:")
    added = run(removed, Enqueue(youtube_id=video, next=first))
    done = keep_trying(added.state, DOWN)
    assert done and tuple(e.qid for e in done.state[QueueState].items) == expected
