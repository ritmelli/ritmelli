from dataclasses import replace

from ritmelli.audio.effects import DeckMoved, SeekDeck
from ritmelli.features.playback.ops.cued import cued
from ritmelli.features.playback.ops.rewound import rewound
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_test import ARMED, MOVED
from ritmelli.features.transition.on_deck_marked import deck_marked
from ritmelli.features.transition.on_deck_marked_test import MARKED
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_resolve_failed_again_test import LOOKUP
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.on_waited_burst_test import WAITED
from ritmelli.features.transition.on_waited_test import ENDED, PLAYING
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, Result

QUEUE = PLAYING[QueueState]
AWAY = next_changed(PLAYING.put(QueueState(items=QUEUE.items[::-1])), NextChanged())
BACK = next_changed(AWAY.state.put(QUEUE), NextChanged()).state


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
    assert rewound(PLAYING.put(replace(ARMED, burst="asked")))[0] == PLAYING.put(ARMED)
    assert BACK[TransitionState].burst == "changed"
    assert rewound(PLAYING)[0] == PLAYING
    due = PLAYING.put(TransitionState(stage="due", burst="asked"))
    for state in (BACK, AWAY.state, due):
        assert rewound(state)[0][TransitionState] == TransitionState()
