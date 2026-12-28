from dataclasses import replace

from ritmelli.audio.effects import DeckMoved, SeekDeck
from ritmelli.features.playback.ops.cued import cued
from ritmelli.features.playback.ops.rewound import rewound
from ritmelli.features.transition import on_waited_test as retry
from ritmelli.features.transition import upcoming_test as upcoming
from ritmelli.features.transition.on_burst_ended import burst_ended
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_overlap_test import OVERLAP
from ritmelli.features.transition.on_deck_changed_test import ARMED, MOVED, PLAN
from ritmelli.features.transition.on_deck_marked import deck_marked
from ritmelli.features.transition.on_deck_marked_test import MARKED
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_next_changed_test import WAIT
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.state import BurstEnded, NextChanged, TransitionState
from ritmelli.kernel import Effect, Outcome, Result, State

WAITED = replace(retry.ENDED, of=WAIT)
CHANGED = TransitionState(stage="due", burst="changed")
BACK = retry.PLAYING.put(CHANGED)


def finish(state: State, after: State | None = None) -> Outcome[Result]:
    [end] = waited(state, WAITED).events
    assert isinstance(end, BurstEnded) and end.of is WAIT
    assert end.feature == NextChanged.feature
    return burst_ended(after or state, end)


def told(state: State, *effects: Effect) -> State:
    away = next_changed(state, NextChanged())
    back = next_changed(away.state, NextChanged())
    assert away.effects == (*effects, WAIT) and back.effects == (WAIT,)
    assert away.effects[-1] is not back.effects[0]
    return back.state


def only_after_mark[R: Result](jump: Outcome[R], seek: SeekDeck) -> None:
    assert jump.effects == (seek,)
    moved = cued(jump.state, DeckMoved(seek, 9, seek.seconds))
    for each in (jump.state, moved.state):
        assert waited(each, retry.ENDED) == waited(each, WAITED) == Outcome(each)
    changed = deck_changed(moved.state, MOVED)
    assert changed.effects == (MARKED.of,)
    assert deck_marked(changed.state, MARKED).effects == (retry.LOOKUP,)


def test_a_jump_clears_the_wait_but_keeps_the_arm_until_the_deck_moves() -> None:
    for burst in ("asked", None):
        armed = retry.PLAYING.put(replace(ARMED, burst=burst, done=PLAN))
        jumped, _ = rewound(armed)
        assert jumped[TransitionState] == TransitionState(armed=ARMED.armed, done=PLAN)
        assert next_changed(jumped, NextChanged()) == Outcome(jumped)
    for state in (retry.PLAYING.put(OVERLAP), retry.ON_AIR):
        assert rewound(state)[0] == state
    idle = upcoming.PLAYING.put(TransitionState(burst="asked"))
    assert next_changed(idle, NextChanged()) == Outcome(idle)
    for state in (BACK, retry.PLAYING, idle):
        assert rewound(state)[0][TransitionState] == TransitionState()
