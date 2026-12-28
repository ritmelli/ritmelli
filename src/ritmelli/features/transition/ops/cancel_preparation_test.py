from dataclasses import replace

from ritmelli.audio.effects import DeckMoved, DropTransition, SeekDeck
from ritmelli.features.playback.ops.cued import cued
from ritmelli.features.playback.state import Anchor, PlaybackState
from ritmelli.features.transition import on_deck_marked_test as mark
from ritmelli.features.transition import on_transition_planned_test as plan
from ritmelli.features.transition import on_waited_test as retry
from ritmelli.features.transition.on_deck_changed_overlap_test import OVERLAP
from ritmelli.features.transition.on_deck_changed_test import ARMED, MOVED, deck_changed
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.ops.cancel_preparation import cancel_preparation
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, Result
from ritmelli.sources.effects import Resolved
from ritmelli.testing import Filled, run

PENDING = mark.deck_marked(retry.QUEUED.put(mark.WAITING), mark.MARKED)
CANCEL = DropTransition(lane=PENDING.effects[0].lane)


def only_after_mark[R: Result](command: Filled[R], seek: SeekDeck) -> None:
    loading = PlaybackState(retry.ONE, "loading", starting=True, load_sent=True)
    sent = retry.ON_AIR.put(replace(loading, anchor=Anchor(0, 9)))
    assert run(sent.put(ARMED), command).effects == (DropTransition(), seek)
    assert run(retry.ON_AIR.put(ARMED), command).effects == (DropTransition(), seek)
    jump = run(retry.PLAYING, command)
    assert jump.effects == (seek,)
    assert run(PENDING.state, command) == replace(jump, effects=(CANCEL, seek))
    assert jump.state == retry.PLAYING.put(TransitionState())
    moved = cued(jump.state, DeckMoved(seek, 9, seek.seconds))
    for at in (jump.state, moved.state):
        assert retry.waited(at, retry.ENDED) == Outcome(at)
        assert mark.deck_marked(at, mark.MARKED) == Outcome(at)
        assert next_changed(at, NextChanged()) == Outcome(at)
        assert resolved(at, Resolved(retry.LOOKUP, "memory:two")) == Outcome(at)
    changed = deck_changed(moved.state, MOVED)
    assert changed.effects == (mark.MARKED.of,)
    assert mark.deck_marked(changed.state, mark.MARKED).effects == (retry.LOOKUP,)


def test_only_a_live_deck_keeps_the_arm_for_a_late_handover() -> None:
    seek = SeekDeck(0.0)
    for state in (retry.ON_AIR, retry.PLAYING.put(OVERLAP)):
        assert cancel_preparation(state, seek) == (state, (seek,))
    idle = retry.QUEUED.put(TransitionState())
    assert cancel_preparation(PENDING.state, seek) == (idle, (CANCEL, seek))
    for state in (retry.PLAYING, retry.PLAYING.put(mark.WAITING)):
        assert cancel_preparation(state, seek) == (idle, (seek,))
    held = retry.PLAYING.put(TransitionState(armed=ARMED.armed, done=plan.PLAN))
    for mix in (ARMED, replace(ARMED, stage="planning")):
        before = retry.PLAYING.put(replace(mix, done=plan.PLAN))
        assert cancel_preparation(before, seek) == (held, (DropTransition(), seek))
    late = plan.transition_planned(held, plan.PLANNED)
    assert late == Outcome(held, plan.DROPPED)
    stopped = held.put(PlaybackState())
    idle = stopped.put(TransitionState(done=plan.PLAN))
    assert cancel_preparation(stopped) == (idle, ())
