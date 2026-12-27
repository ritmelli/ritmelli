from dataclasses import replace

from ritmelli.audio.effects import DeckMoved, SeekDeck
from ritmelli.features.playback.ops.cued import cued
from ritmelli.features.playback.ops.rewound import rewound
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_overlap_test import OVERLAP
from ritmelli.features.transition.on_deck_changed_test import ARMED, MOVED, ONE_AGAIN
from ritmelli.features.transition.on_deck_marked import deck_marked
from ritmelli.features.transition.on_deck_marked_test import MARKED
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_resolve_failed_again_test import LOOKUP, ON_AIR
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.on_waited_burst_test import CHANGED, WAITED
from ritmelli.features.transition.on_waited_test import ENDED, PLAYING
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, Result

QUEUE = PLAYING[QueueState]
BACK = PLAYING.put(CHANGED)


def only_after_mark[R: Result](jump: Outcome[R], seek: SeekDeck) -> None:
    assert jump.effects == (seek,)
    moved = cued(jump.state, DeckMoved(seek, 9, seek.seconds))
    for each in (jump.state, moved.state):
        assert waited(each, ENDED) == Outcome(each)
        assert waited(each, WAITED) == Outcome(each)
    changed = deck_changed(moved.state, MOVED)
    assert changed.effects == (MARKED.of,)
    assert deck_marked(changed.state, MARKED).effects == (LOOKUP,)


def test_a_jump_clears_the_wait_but_keeps_the_arm_until_the_deck_moves() -> None:
    queued = replace(QUEUE, items=(ONE_AGAIN, *QUEUE.items))
    for burst in ("asked", None):
        armed = PLAYING.put(queued).put(replace(ARMED, burst=burst))
        jumped = rewound(armed)[0].put(QUEUE)
        assert jumped[TransitionState] == TransitionState(armed=ARMED.armed)
        assert next_changed(jumped, NextChanged()) == Outcome(jumped)
    for state in (PLAYING.put(OVERLAP), ON_AIR):
        assert rewound(state)[0] == state
    for state in (BACK, PLAYING, PLAYING.put(TransitionState(burst="asked"))):
        assert rewound(state)[0][TransitionState] == TransitionState()
