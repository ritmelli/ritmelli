from dataclasses import replace

from ritmelli.audio.effects import DeckResumed, ResumeDeck
from ritmelli.features.playback.ops.paused import paused
from ritmelli.features.playback.ops.resumed import resumed
from ritmelli.features.playback.ops.spun import spun
from ritmelli.features.playback.ops.stopped import stopped
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.went_ahead import went_ahead
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_test import MOVED, ONE, PLAN
from ritmelli.features.transition.on_deck_marked import deck_marked
from ritmelli.features.transition.on_deck_marked_test import MARKED
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.features.transition.tuning import TRY_AGAIN_AFTER
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import Resolve, ResolveFailed

SIMILAR = Entry("q20", "youtube:similar0002", "Two", similar=True)
CHOSEN = replace(SIMILAR, similar=False)
AFTER = Entry("q21", "youtube:similar0003", "Three", similar=True)
LOOKUP = Resolve(SIMILAR.ref, lane="transition.next")
RECOMMENDED = replace(LOOKUP, similar=True, on_air=ONE.ref)
REFUSED = ResolveFailed(LOOKUP, "Video unavailable. This video is not available")
DENIED = replace(REFUSED, of=RECOMMENDED)
GONE = "the youtube source quit without an answer"
CANCELLED = ResolveFailed(RECOMMENDED, "no longer requested")
MOVED_AFTER = replace(AFTER, pinned=True)
BACK = QueueState(items=(SIMILAR, MOVED_AFTER))
OFFLINE = ResolveFailed(LOOKUP, "<urlopen error [Errno 11001] getaddrinfo failed>")
CUT = ResolveFailed(LOOKUP, "('Connection aborted.', RemoteDisconnected())")
AGAIN = Wait(TRY_AGAIN_AFTER, lane="transition.again:mock:one q20 youtube:similar0002")
ON_AIR = State().put(PlaybackState(ONE, "playing"))


def _finding(first: Entry) -> State:
    queue = QueueState(items=(first, AFTER))
    return ON_AIR.put(queue).put(TransitionState(stage="finding", qid="q20"))


def test_the_entry_whose_lookup_the_internet_failed_is_tried_again() -> None:
    state = _finding(CHOSEN)
    due = state.put(TransitionState(stage="due"))
    for failed in (OFFLINE, CUT):
        assert resolve_failed(state, failed) == Outcome(due, effects=(AGAIN,))
    writes = ("[Errno 32] Broken pipe", "[Errno 22] Invalid argument")
    for first in (SIMILAR, replace(SIMILAR, pinned=True)):
        state = _finding(first)
        due = state.put(TransitionState(stage="due", qid=SIMILAR.qid, burst="asked"))
        for reason in (OFFLINE.reason, GONE, *writes):
            failed = ResolveFailed(replace(RECOMMENDED, attempt=3), reason)
            assert resolve_failed(state, failed) == Outcome(due, effects=(AGAIN,))


def test_a_cancelled_lookup_resumes_if_the_first_entry_is_back() -> None:
    ahead = _finding(SIMILAR).put(QueueState(items=(MOVED_AFTER, SIMILAR)))
    state = ahead.put(BACK)
    restarted = resolve_failed(state, CANCELLED)
    assert restarted == Outcome(state, effects=(RECOMMENDED,))
    for failure in (CANCELLED, DENIED):
        early = resolve_failed(ahead, failure)
        expected = TransitionState(
            stage="due", qid=None if failure is DENIED else SIMILAR.qid
        )
        assert early == Outcome(ahead.put(expected))
        assert next_changed(early.state.put(BACK), NextChanged()) == restarted
        off, _ = stopped(early.state)
        assert next_changed(off, NextChanged()) == Outcome(off)
    displaced = ahead.put(QueueState(items=(MOVED_AFTER, CHOSEN)))
    chosen = resolve_failed(displaced, replace(CANCELLED, of=LOOKUP))
    restored, _ = paused(chosen.state.put(QueueState(items=(CHOSEN, MOVED_AFTER))))
    assert next_changed(restored, NextChanged()).effects == (LOOKUP,)
    assert next_changed(state, NextChanged()) == Outcome(state)
    planned = state.put(TransitionState(stage="planning", qid=SIMILAR.qid))
    assert resolve_failed(planned, CANCELLED) == Outcome(planned)
    idle, _ = stopped(state)
    other = state.put(PlaybackState(replace(ONE, ref=AFTER.ref), "playing"))
    repeat = state.put(PlaybackState(ONE, "playing", repeat=True))
    for left in (idle, state.put(PlaybackState()), other, repeat):
        released = resolve_failed(left, CANCELLED)
        assert released == Outcome(left.put(TransitionState()))
        assert next_changed(released.state, NextChanged()) == released
    displaced, _ = stopped(ahead)
    assert next_changed(displaced, NextChanged()) == Outcome(displaced)
    off, _ = stopped(planned)
    assert next_changed(off, NextChanged()) == Outcome(off)
    assert deck_changed(off, MOVED).effects == ()


def test_a_pause_after_restoring_the_order_waits_for_one_lookup_after_resume() -> None:
    ahead = _finding(SIMILAR).put(QueueState(items=(MOVED_AFTER, SIMILAR)))
    for early in (True, False):
        before = resolve_failed(ahead, CANCELLED).state if early else ahead
        held, _ = paused(before.put(BACK))
        lost = Outcome[Result](held) if early else resolve_failed(held, CANCELLED)
        first = next_changed(lost.state, NextChanged())
        second = next_changed(first.state, NextChanged())
        (wait,) = lost.effects + first.effects + second.effects
        assert isinstance(wait, Wait) and wait == AGAIN
        ended = Waited(wait, "now")
        assert waited(second.state, ended) == Outcome(second.state, effects=(wait,))
        playing = resumed(second.state)
        assert playing.effects == (ResumeDeck(),)
        on = spun(playing.state, DeckResumed(ResumeDeck(), 960, 20.0))
        found = waited(on.state, ended)
        assert found.effects == (RECOMMENDED,)
        assert waited(found.state, ended) == Outcome(found.state)
        assert next_changed(found.state, NextChanged()) == Outcome(found.state)


def test_a_refused_recommendation_is_tried_again_unless_moved() -> None:
    first = _finding(SIMILAR)
    denied = resolve_failed(first, DENIED)
    due = first.put(TransitionState(stage="due", qid=SIMILAR.qid, burst="asked"))
    assert denied == Outcome(due, effects=(AGAIN,))
    assert next_changed(due, NextChanged()) == Outcome(due)
    empty = due.put(QueueState())
    assert next_changed(empty, NextChanged()) == Outcome(
        empty.put(TransitionState(stage="due"))
    )
    held, _ = paused(first)
    marked = deck_changed(held, MOVED)
    assert deck_marked(marked.state, MARKED).effects == (RECOMMENDED,)
    assert resolve_failed(held, DENIED).effects == (AGAIN,)
    (timer,) = denied.effects
    assert isinstance(timer, Wait)
    for entry in (CHOSEN, replace(SIMILAR, pinned=True)):
        changed = due.put(QueueState(items=(entry, AFTER)))
        assert waited(changed, Waited(timer, "now")) == Outcome(changed)
    assert waited(denied.state, Waited(timer, "now")) == Outcome(
        first, effects=(RECOMMENDED,)
    )
    queued = ON_AIR.put(QueueState(items=(AFTER,)))
    left = queued.put(TransitionState(stage="due"))
    found = next_changed(left, NextChanged())
    lookup = replace(RECOMMENDED, ref=AFTER.ref)
    assert found.effects == (lookup,)
    refused = resolve_failed(found.state, replace(REFUSED, of=lookup))
    (again,) = refused.effects
    assert isinstance(again, Wait) and again.seconds == TRY_AGAIN_AFTER
    ended = Waited(again, "now")
    assert waited(refused.state, ended) == found
    moved = found.state.put(QueueState(items=(replace(AFTER, pinned=True), CHOSEN)))
    pinned = resolve_failed(moved, replace(REFUSED, of=lookup))
    assert pinned.effects == ()
    assert next_changed(pinned.state, NextChanged()) == pinned
    held, _ = paused(moved)
    assert resolve_failed(held, replace(REFUSED, of=lookup)).effects == ()
    assert waited(pinned.state, ended) == Outcome(pinned.state)
    retry = deck_marked(deck_changed(left, MOVED).state, MARKED)
    retry_failed = resolve_failed(retry.state, replace(OFFLINE, of=lookup))
    (offline,) = retry_failed.effects
    assert isinstance(offline, Wait) and offline.lane == again.lane
    assert waited(pinned.state, Waited(offline, "now")).effects == ()
    retried = retry_failed.state.put(moved[QueueState])
    assert waited(retried, Waited(offline, "now")).effects == (lookup,)


def test_a_similar_entry_with_a_try_left_asks_it_and_waits_for_nothing() -> None:
    state = _finding(SIMILAR)
    left = replace(RECOMMENDED, attempt=2, until=15.0)
    played = went_ahead(state, qid=AFTER.qid)
    assert played is not None and played.state[QueueState].items == (SIMILAR,)
    released = played.state.put(TransitionState())
    chosen = went_ahead(_finding(CHOSEN), qid=AFTER.qid)
    assert chosen is not None
    late = ResolveFailed(LOOKUP, GONE, replace(LOOKUP, attempt=2, until=15.0))
    assert resolve_failed(chosen.state, late) == Outcome(
        chosen.state.put(TransitionState())
    )
    pinned = _finding(replace(SIMILAR, pinned=True))
    for reason in (OFFLINE.reason, REFUSED.reason, GONE):
        tried = ResolveFailed(RECOMMENDED, reason, left)
        assert resolve_failed(state, tried) == Outcome(state, reply_on=left)
        assert resolve_failed(played.state, tried) == Outcome(released)
        for status in ("paused", "loading"):
            for queued in (state, pinned):
                held = queued.put(PlaybackState(ONE, status))
                due = held.put(
                    TransitionState(stage="due", qid=SIMILAR.qid, burst="asked")
                )
                assert resolve_failed(held, tried) == Outcome(due, effects=(AGAIN,))


def test_a_failed_lookup_keeps_the_transition_that_came_and_the_one_armed() -> None:
    finding = TransitionState(
        done=PLAN, stage="finding", qid="q20", armed=Armed(AFTER, PLAN)
    )
    state = _finding(CHOSEN).put(finding)
    due = replace(finding, stage="due", qid=None)
    assert resolve_failed(state, REFUSED) == Outcome(state.put(due))
