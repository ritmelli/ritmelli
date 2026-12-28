from typing import Literal

import pytest

from ritmelli.audio.effects import DropTransition, SeekDeck
from ritmelli.features.playback.ops.rewound import rewound
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_test import MOVED, ONE, PLAN
from ritmelli.features.transition.on_deck_marked import deck_marked
from ritmelli.features.transition.on_deck_marked_test import MARKED
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_next_changed_test import TWO
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.on_waited_quiet_test import QUIET
from ritmelli.features.transition.ops.sought import sought
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.kernel import Outcome, State

PLAYING = State().put(PlaybackState(ONE, "playing")).put(QueueState(items=(TWO,)))
ARMED = Armed(TWO, PLAN)
SEEK = SeekDeck(30.0)


@pytest.mark.parametrize(
    ("stage", "drop"),
    [
        ("waiting", ()),
        ("due", ()),
        ("finding", ()),
        ("planning", (DropTransition(),)),
        ("armed", (DropTransition(),)),
    ],
)
def test_a_seek_or_a_restart_drops_the_mix_and_asks_none_before_the_new_position(
    stage: Literal["waiting", "due", "finding", "planning", "armed"],
    drop: tuple[DropTransition, ...],
) -> None:
    coming = PLAN if stage == "armed" else None
    qid = "q2" if stage in ("finding", "planning", "armed") else None
    start = PLAYING.put(TransitionState(coming, None, stage, qid, ARMED, "changed"))
    idle = start.put(TransitionState(coming, armed=ARMED))
    assert sought(start, SEEK) == Outcome(idle, effects=(*drop, SEEK))
    assert rewound(start) == Outcome(idle, effects=(*drop, SeekDeck(0.0)))
    assert rewound(idle) == Outcome(idle, effects=(SeekDeck(0.0),))
    for ignored in (
        deck_marked(idle, MARKED),
        waited(idle, QUIET),
        next_changed(idle, NextChanged()),
    ):
        assert ignored == Outcome(idle)
    waiting = idle.put(TransitionState(stage="waiting", armed=ARMED))
    assert deck_changed(idle, MOVED) == Outcome(waiting, effects=(MARKED.of,))
    stopped = deck_changed(idle.put(PlaybackState()), MOVED).state
    kept = None if stage == "armed" else ARMED
    assert stopped[TransitionState] == TransitionState(armed=kept)


def test_a_seek_in_the_overlap_or_with_no_transition_leaves_the_state() -> None:
    overlap = PLAYING.put(TransitionState(done=PLAN, stage="overlap", armed=ARMED))
    missed = PLAYING.put(TransitionState(burst="asked"))
    for start in (overlap, missed):
        assert sought(start, SEEK) == Outcome(start, effects=(SEEK,))
