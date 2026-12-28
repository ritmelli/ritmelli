from dataclasses import replace

from ritmelli.audio.effects import DeckMoved, DropTransition, SeekDeck
from ritmelli.features.playback.ops.cued import cued
from ritmelli.features.transition import on_waited_test as retry
from ritmelli.features.transition import upcoming_test as upcoming
from ritmelli.features.transition.on_burst_ended import burst_ended
from ritmelli.features.transition.on_deck_changed_overlap_test import OVERLAP
from ritmelli.features.transition.on_deck_changed_test import ARMED, MOVED, PLAN
from ritmelli.features.transition.on_deck_marked_test import MARKED, deck_marked
from ritmelli.features.transition.on_next_changed_test import WAIT, next_changed
from ritmelli.features.transition.ops.no_burst import no_burst
from ritmelli.features.transition.state import BurstEnded, NextChanged, TransitionState
from ritmelli.kernel import Effect, Outcome, Result, State
from ritmelli.testing import Filled, run

WAITED = replace(retry.ENDED, of=WAIT)
CHANGED = TransitionState(stage="due", burst="changed")


def finish(state: State, after: State | None = None) -> Outcome[Result]:
    [end] = retry.waited(state, WAITED).events
    assert isinstance(end, BurstEnded) and end.of is WAIT
    assert end.feature == NextChanged.feature
    return burst_ended(after or state, end)


def told(state: State, *effects: Effect, swapped: bool = False) -> State:
    away = next_changed(state, NextChanged())
    back = next_changed(away.state, NextChanged(swapped=swapped))
    assert away.effects == (*effects, WAIT) and back.effects == (WAIT,)
    assert away.effects[-1] is not back.effects[0]
    return back.state


def only_after_mark[R: Result](command: Filled[R], seek: SeekDeck) -> None:
    shelf = retry.QueueState((replace(retry.CHOSEN, ref="shelf:r2"),))
    planning = TransitionState(stage="planning", qid=retry.CHOSEN.qid)
    held = run(retry.ON_AIR.put(shelf).put(planning), command)
    assert held.effects == (DropTransition(), seek)
    jump = run(retry.PLAYING.put(CHANGED), command)
    assert jump.effects == (seek,)
    moved = cued(jump.state, DeckMoved(seek, 9, seek.seconds))
    for at in (jump.state, moved.state):
        assert retry.waited(at, retry.ENDED) == retry.waited(at, WAITED) == Outcome(at)
    changed = upcoming.deck_changed(moved.state, MOVED)
    assert changed.effects == (MARKED.of,)
    assert deck_marked(changed.state, MARKED).effects == (retry.LOOKUP,)


def test_a_jump_clears_the_wait_but_keeps_the_arm_until_the_deck_moves() -> None:
    seek = SeekDeck(0.0)
    jumped = retry.PLAYING.put(TransitionState(armed=ARMED.armed, done=PLAN))
    planning = replace(ARMED, stage="planning", coming=None)
    for mix in (planning, ARMED, replace(ARMED, burst="asked")):
        before = retry.PLAYING.put(replace(mix, done=PLAN))
        assert no_burst(before, seek) == (jumped, (DropTransition(), seek))
    assert next_changed(jumped, NextChanged()) == Outcome(jumped)
    for state in (retry.PLAYING.put(OVERLAP), retry.ON_AIR):
        assert no_burst(state, seek) == (state, (seek,))
    idle = upcoming.PLAYING.put(TransitionState(burst="asked"))
    assert next_changed(idle, NextChanged()) == Outcome(idle)
    for state in (retry.PLAYING.put(CHANGED), retry.PLAYING, idle):
        assert no_burst(state, seek) == (state.put(TransitionState()), (seek,))
