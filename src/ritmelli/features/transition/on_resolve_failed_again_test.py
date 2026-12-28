from dataclasses import replace
from itertools import product

from ritmelli.audio import effects
from ritmelli.features.playback.ops.paused import paused
from ritmelli.features.playback.ops.resumed import resumed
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
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_transition_failed import transition_failed
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.features.transition.tuning import TRY_AGAIN_AFTER
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed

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
PINNED = replace(SIMILAR, pinned=True)
BACK_PINNED = QueueState(items=(PINNED, MOVED_AFTER))
OFFLINE = ResolveFailed(LOOKUP, "<urlopen error [Errno 11001] getaddrinfo failed>")
CUT = ResolveFailed(LOOKUP, "('Connection aborted.', RemoteDisconnected())")
AGAIN = Wait(TRY_AGAIN_AFTER, lane="transition.again:mock:one q20 youtube:similar0002")
ON_AIR = State().put(PlaybackState(ONE, "playing"))
RETRY = TransitionState(stage="due", qid=SIMILAR.qid, burst="asked")
ENDED = Waited(AGAIN, "now")


def _finding(first: Entry) -> State:
    queue = QueueState(items=(first, AFTER))
    return ON_AIR.put(queue).put(TransitionState(stage="finding", qid="q20"))


def test_the_entry_whose_lookup_the_internet_failed_is_tried_again() -> None:
    state = _finding(CHOSEN)
    due = state.put(RETRY)
    for failed in (OFFLINE, CUT):
        assert resolve_failed(state, failed) == Outcome(due, effects=(AGAIN,))
    writes = ("[Errno 32] Broken pipe", "[Errno 22] Invalid argument")
    for entry in (SIMILAR, PINNED):
        state = _finding(entry)
        for reason in (OFFLINE.reason, CUT.reason, GONE, *writes):
            failed = ResolveFailed(replace(RECOMMENDED, attempt=3), reason)
            assert resolve_failed(state, failed) == Outcome(state.put(RETRY), (AGAIN,))


def test_a_cancelled_lookup_resumes_if_the_first_entry_is_back() -> None:
    ahead = _finding(SIMILAR).put(QueueState(items=(MOVED_AFTER, SIMILAR)))
    state = ahead.put(BACK)
    restarted = resolve_failed(state, CANCELLED)
    assert restarted == Outcome(state, effects=(RECOMMENDED,))
    for failure, qid in ((CANCELLED, SIMILAR.qid), (DENIED, None)):
        early = resolve_failed(ahead, failure)
        assert early == Outcome(ahead.put(TransitionState(stage="due", qid=qid)))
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
    for pending in (ahead, planned):
        off, _ = stopped(pending)
        assert next_changed(off, NextChanged()) == Outcome(off)
        assert deck_changed(off, MOVED).effects == ()


def test_a_pause_after_restoring_the_order_waits_for_one_lookup_after_resume() -> None:
    ahead = _finding(SIMILAR).put(QueueState(items=(MOVED_AFTER, SIMILAR)))
    for early, back in product((False, True), (BACK_PINNED, BACK)):
        before = resolve_failed(ahead, CANCELLED).state if early else ahead
        held, _ = paused(before.put(back))
        lost = Outcome[Result](held) if early else resolve_failed(held, CANCELLED)
        first = next_changed(lost.state, NextChanged())
        second = next_changed(first.state, NextChanged())
        assert lost.effects + first.effects + second.effects == (AGAIN,)
        assert waited(second.state, ENDED) == Outcome(second.state, (AGAIN,))
        moved = second.state.put(QueueState(items=(MOVED_AFTER, back.items[0])))
        unrelated = Waited(replace(AGAIN, lane="queue.again"), "now")
        assert waited(moved, unrelated) == Outcome(moved)
        expired = waited(moved, ENDED)
        assert not expired.effects
        returned = expired.state.put(back)
        assert waited(returned, ENDED) == Outcome(returned)
        restored = next_changed(returned, NextChanged())
        assert restored == Outcome(held.put(RETRY), (AGAIN,))
        assert next_changed(restored.state, NextChanged()) == Outcome(restored.state)
        playing = resumed(restored.state)
        assert playing.effects == (effects.ResumeDeck(),)
        found = waited(playing.state, ENDED)
        assert found.effects == (RECOMMENDED,)
        assert waited(found.state, ENDED) == Outcome(found.state)
        assert next_changed(found.state, NextChanged()) == Outcome(found.state)


def test_a_refused_recommendation_is_tried_again_unless_moved() -> None:
    first = _finding(SIMILAR)
    due = first.put(replace(RETRY, burst="changed"))
    assert resolve_failed(first, DENIED) == Outcome(due, (AGAIN,))
    for event in (NextChanged(), NextChanged(AFTER.qid)):
        assert next_changed(due, event) == Outcome(due)
    displaced = due.put(QueueState(items=(MOVED_AFTER, SIMILAR)))
    assert waited(displaced, ENDED) == Outcome(displaced, (AGAIN,))
    empty = next_changed(due.put(QueueState()), NextChanged())
    assert empty.state[TransitionState] == TransitionState(stage="due")
    assert waited(due, ENDED) == Outcome(first, (RECOMMENDED,))
    for entry in (CHOSEN, PINNED):
        changed = due.put(QueueState(items=(entry, AFTER)))
        assert waited(changed, ENDED) == Outcome(changed)
    single = first.put(QueueState(items=(SIMILAR,)))
    held, _ = paused(single)
    marked = deck_marked(deck_changed(held, MOVED).state, MARKED)
    assert marked.effects == (RECOMMENDED,)
    denied = resolve_failed(held, DENIED)
    assert denied == Outcome(held.put(due[TransitionState]), (AGAIN,))
    assert waited(denied.state, ENDED) == denied
    retry = deck_marked(deck_changed(due, MOVED).state, MARKED)
    lost = resolve_failed(retry.state, replace(OFFLINE, of=RECOMMENDED))
    assert lost.effects == (AGAIN,)
    moved = lost.state.put(BACK_PINNED)
    assert waited(moved, ENDED).effects == (RECOMMENDED,)
    paused_first, _ = paused(first)
    cancelled = resolve_failed(paused_first, CANCELLED)
    ahead = QueueState(items=(MOVED_AFTER, PINNED))
    armed = TransitionState(stage="armed", qid=SIMILAR.qid, armed=Armed(SIMILAR, PLAN))
    fresh = replace(RECOMMENDED, ref=AFTER.ref)
    dropping = next_changed(paused_first.put(armed).put(ahead), NextChanged())
    assert dropping.effects == (effects.DropTransition(), fresh)
    moved_up = next_changed(cancelled.state.put(ahead), NextChanged())
    assert moved_up.effects == (fresh,)
    back = next_changed(resumed(moved_up.state).state.put(BACK_PINNED), NextChanged())
    assert back.effects == (RECOMMENDED,)
    refused = resolve_failed(back.state, DENIED)
    assert not refused.effects
    assert next_changed(refused.state, NextChanged()) == refused
    assert waited(refused.state, ENDED) == refused


def test_a_similar_entry_with_a_try_left_asks_it_and_waits_for_nothing() -> None:
    state, similar = _finding(SIMILAR), RECOMMENDED
    left = replace(similar, attempt=2, until=15.0)
    played = went_ahead(state, qid=AFTER.qid)
    assert played is not None and played.state[QueueState].items == (SIMILAR,)
    released = played.state.put(TransitionState())
    chosen = went_ahead(_finding(CHOSEN), qid=AFTER.qid)
    assert chosen is not None
    late = ResolveFailed(LOOKUP, GONE, replace(LOOKUP, attempt=2, until=15.0))
    cleared = chosen.state.put(TransitionState())
    assert resolve_failed(chosen.state, late) == Outcome(cleared)
    pinned = _finding(PINNED)
    for failed in (OFFLINE, REFUSED, late):
        tried = replace(failed, of=similar, again=left)
        assert resolve_failed(state, tried) == Outcome(state, reply_on=left)
        assert resolve_failed(played.state, tried) == Outcome(released)
        for status, queued in product(("paused", "loading"), (state, pinned)):
            held = queued.put(PlaybackState(ONE, status))
            assert resolve_failed(held, tried) == Outcome(held.put(RETRY), (AGAIN,))


def test_a_failed_lookup_keeps_the_transition_that_came_and_the_one_armed() -> None:
    finding = TransitionState(
        done=PLAN, stage="finding", qid="q20", armed=Armed(AFTER, PLAN)
    )
    state = _finding(CHOSEN).put(finding)
    due = replace(finding, stage="due", qid=None)
    assert resolve_failed(state, REFUSED) == Outcome(state.put(due))
    first = _finding(SIMILAR)
    lost = resolve_failed(first, replace(OFFLINE, of=RECOMMENDED))
    chosen = lost.state.put(state[QueueState])
    asked = next_changed(chosen, NextChanged(CHOSEN.qid))
    assert asked.effects == (LOOKUP,)
    refused = resolve_failed(asked.state, REFUSED)
    assert waited(refused.state, ENDED) == refused
    denied = resolve_failed(first, DENIED)
    assert lost.effects == denied.effects == (AGAIN,)
    seek = deck_marked(deck_changed(denied.state, MOVED).state, MARKED)
    stream = Resolved(RECOMMENDED, "https://a.example/two", "similar0002")
    plan = resolved(seek.state, stream)
    (effect,) = plan.effects
    assert isinstance(effect, effects.PrepareTransition)
    shelf = replace(AFTER, ref="shelf:r2")
    displaced = plan.state.put(QueueState(items=(shelf, SIMILAR)))
    short = effects.TransitionFailed(effect, "short_start")
    assert transition_failed(plan.state, short).effects == (AGAIN,)
    assert not transition_failed(displaced, short).effects
    failed = transition_failed(plan.state, effects.TransitionFailed(effect, "no_end"))
    assert waited(failed.state, ENDED) == failed
