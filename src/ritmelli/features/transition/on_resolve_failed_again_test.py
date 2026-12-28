from dataclasses import replace
from itertools import product

from ritmelli.audio import effects
from ritmelli.features.playback.ops.paused import paused
from ritmelli.features.playback.ops.resumed import resumed
from ritmelli.features.playback.ops.stopped import stopped
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.next_changed import next_changed as notices
from ritmelli.features.queue.ops.went_ahead import went_ahead
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_test import MOVED, ONE, PLAN
from ritmelli.features.transition.on_deck_marked import deck_marked
from ritmelli.features.transition.on_deck_marked_test import MARKED
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_transition_failed import transition_failed
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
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
SECOND = replace(RECOMMENDED, attempt=2, until=15.0)
RETRYING = ResolveFailed(RECOMMENDED, GONE, SECOND)
CANCELLED = ResolveFailed(RECOMMENDED, "no longer requested")
MOVED_AFTER = replace(AFTER, pinned=True)
BACK = QueueState(items=(SIMILAR, MOVED_AFTER))
PINNED = replace(SIMILAR, pinned=True)
BACK_PINNED = QueueState(items=(PINNED, MOVED_AFTER))
OFFLINE = ResolveFailed(LOOKUP, "<urlopen error [Errno 11001] getaddrinfo failed>")
CUT = ResolveFailed(LOOKUP, "('Connection aborted.', RemoteDisconnected())")
AGAIN = Wait(20.0, lane="transition.again:mock:one q20 youtube:similar0002")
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
    for failure in (CANCELLED, RETRYING):
        pending = resolve_failed(ahead, failure)
        assert isinstance(notice := pending.events[0], NextChanged)
        late = resolve_failed(state, failure)
        assert next_changed(pending.state.put(BACK), notice) == late
        assert next_changed(ahead, notice) == Outcome(ahead)
        for fresh in (next_changed(ahead, NextChanged()).state, _finding(CHOSEN)):
            assert next_changed(fresh, notice) == Outcome(fresh)
    assert resolve_failed(state, CANCELLED) == Outcome(state, (RECOMMENDED,))
    assert resolve_failed(state, RETRYING) == Outcome(state, reply_on=SECOND)
    third = replace(SECOND, attempt=3)
    assert resolve_failed(state, ResolveFailed(SECOND, GONE, third)).reply_on == third
    assert resolve_failed(state, ResolveFailed(third, GONE)).effects == (AGAIN,)
    idle, _ = stopped(ahead)
    other = state.put(PlaybackState(replace(ONE, ref=AFTER.ref), "playing"))
    repeat = state.put(PlaybackState(ONE, "playing", repeat=True))
    for left in (idle, state.put(PlaybackState()), other, repeat):
        released = resolve_failed(left, CANCELLED)
        assert released == Outcome(left.put(TransitionState()))
        assert next_changed(released.state, NextChanged()) == released
    held, _ = paused(state)
    cancelled = resolve_failed(held, CANCELLED)
    ahead = QueueState(items=(MOVED_AFTER, PINNED))
    armed = TransitionState(stage="armed", qid=SIMILAR.qid, armed=Armed(SIMILAR, PLAN))
    dropping = next_changed(held.put(armed).put(ahead), NextChanged())
    moved_up = next_changed(cancelled.state.put(ahead), NextChanged())
    assert moved_up.effects == (replace(RECOMMENDED, ref=AFTER.ref),)
    assert dropping.effects == (effects.DropTransition(), *moved_up.effects)
    back = next_changed(resumed(moved_up.state).state.put(BACK_PINNED), NextChanged())
    assert back.effects == (RECOMMENDED,)
    refused = resolve_failed(back.state, DENIED)
    assert not refused.effects
    assert waited(refused.state, ENDED) == refused


def test_failures_before_and_after_restoring_the_order_wait_through_pause() -> None:
    failures = (DENIED, replace(OFFLINE, of=RECOMMENDED), CANCELLED, RETRYING, OFFLINE)
    for failure, pinned, early in product(failures, (True, False), (True, False)):
        entry = (PINNED if pinned else SIMILAR) if failure.of.similar else CHOSEN
        held, _ = paused(_finding(entry))
        back = QueueState(items=(entry, AFTER if pinned else MOVED_AFTER))
        moved = QueueState(items=back.items[::-1])
        failed = resolve_failed(held.put(moved if early else back), failure)
        if early:
            assert failed.reply_on is None
            fresh = next_changed(failed.state, NextChanged())
            assert fresh.effects == (replace(RECOMMENDED, ref=AFTER.ref),)
        first = next_changed(failed.state.put(back), NextChanged())
        due = first.state
        assert next_changed(due, NextChanged()) == Outcome(due)
        waits = () if back.items[0].pinned and failure == DENIED else (AGAIN,)
        assert failed.effects + first.effects == waits
        assert waited(due, ENDED) == Outcome(due, waits)
        if failure in (CANCELLED, OFFLINE):
            away = due.put(moved)
            unrelated = Waited(replace(AGAIN, lane="queue.again"), "now")
            assert waited(away, unrelated) == Outcome(away)
            expired = waited(away if early else due, ENDED)
            returned = expired.state.put(back)
            changed = next_changed(returned, notices(due, away)[0])
            assert expired.effects == (() if early else (AGAIN,))
            assert expired.effects + changed.effects == (AGAIN,)
            assert next_changed(changed.state, notices(away, due)[0]) == Outcome(due)
            live = next_changed(resumed(returned).state, NextChanged())
            assert live.effects == ((failure.of,) if early else ())
        playing = resumed(due)
        assert playing.effects == (effects.ResumeDeck(),)
        assert waited(playing.state, ENDED).effects == ((failure.of,) if waits else ())


def test_a_refused_recommendation_is_tried_again_unless_moved() -> None:
    first = _finding(SIMILAR)
    due = first.put(replace(RETRY, burst="changed"))
    assert resolve_failed(first, DENIED) == Outcome(due, (AGAIN,))
    displaced = due.put(QueueState(items=(MOVED_AFTER, SIMILAR)))
    assert waited(displaced, ENDED) == Outcome(displaced, (AGAIN,))
    empty = next_changed(due.put(QueueState()), NextChanged())
    assert empty.state[TransitionState] == TransitionState(stage="due")
    assert waited(due, ENDED) == Outcome(first, (RECOMMENDED,))
    changed = due.put(BACK_PINNED)
    assert waited(changed, ENDED) == Outcome(changed)
    held, _ = paused(first.put(QueueState(items=(SIMILAR,))))
    marked = deck_marked(deck_changed(held, MOVED).state, MARKED)
    assert marked.effects == (RECOMMENDED,)
    retry = deck_marked(deck_changed(due, MOVED).state, MARKED)
    lost = resolve_failed(retry.state, replace(OFFLINE, of=RECOMMENDED))
    assert lost.effects == (AGAIN,)
    assert waited(lost.state.put(BACK_PINNED), ENDED).effects == (RECOMMENDED,)
    planning = retry.state.put(TransitionState(stage="planning", qid=SIMILAR.qid))
    load = effects.LoadDeck("https://a.example/two", 0.0, False, None, SIMILAR.ref)
    assert resolve_failed(planning, CANCELLED) == Outcome(planning)
    shelf = replace(AFTER, ref="shelf:r2")
    displaced = planning.put(QueueState(items=(shelf, SIMILAR)))
    short = effects.TransitionFailed(effects.PrepareTransition(load), "short_start")
    assert transition_failed(planning, short) == Outcome(planning.put(RETRY), (AGAIN,))
    assert not transition_failed(displaced, short).effects
    failed = transition_failed(planning, replace(short, reason="no_end"))
    assert waited(failed.state, ENDED) == failed


def test_a_similar_entry_with_a_try_left_asks_it_and_waits_for_nothing() -> None:
    state, similar = _finding(SIMILAR), RECOMMENDED
    left = replace(similar, attempt=2, until=15.0)
    for first, lookup in ((CHOSEN, LOOKUP), (SIMILAR, RECOMMENDED)):
        start = _finding(first)
        moved = start.put(QueueState(items=(MOVED_AFTER, first)))
        played = went_ahead(moved, qid=AFTER.qid)
        assert played is not None
        timeout = ResolveFailed(lookup, "the youtube source didn't answer in 15 s")
        for event in (timeout, ResolveFailed(lookup, GONE, replace(lookup, attempt=2))):
            failed = resolve_failed(played.state, event)
            assert failed == Outcome(played.state.put(TransitionState()))
            assert next_changed(failed.state, notices(start, moved)[0]) == failed
    for failed in (OFFLINE, REFUSED):
        tried = replace(failed, of=similar, again=left)
        assert resolve_failed(state, tried) == Outcome(state, reply_on=left)
        for status, queued in product(("paused", "loading"), (state, _finding(PINNED))):
            held = queued.put(PlaybackState(ONE, status))
            assert resolve_failed(held, tried) == Outcome(held.put(RETRY), (AGAIN,))


def test_a_failed_lookup_keeps_the_transition_that_came_and_the_one_armed() -> None:
    finding = TransitionState(
        done=PLAN, stage="finding", qid="q20", armed=Armed(AFTER, PLAN)
    )
    state = _finding(CHOSEN).put(finding)
    due = replace(finding, stage="due", qid=None)
    assert resolve_failed(state, REFUSED) == Outcome(state.put(due))
