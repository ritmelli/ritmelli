from dataclasses import replace

from ritmelli.features.playback.ops.stopped import stopped
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_deck_changed_test import MOVED, ONE, PLAN
from ritmelli.features.transition.on_deck_marked import deck_marked
from ritmelli.features.transition.on_deck_marked_test import MARKED
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_resolve_failed import resolve_failed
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
OFFLINE = ResolveFailed(LOOKUP, "<urlopen error [Errno 11001] getaddrinfo failed>")
CUT = ResolveFailed(LOOKUP, "('Connection aborted.', RemoteDisconnected())")
AGAIN = Wait(20.0, lane="transition.again:mock:one q20 youtube:similar0002")
ON_AIR = State().put(PlaybackState(ONE, "playing"))


def _finding(first: Entry) -> State:
    queue = QueueState(items=(first, AFTER))
    return ON_AIR.put(queue).put(TransitionState(stage="finding", qid="q20"))


def test_the_entry_whose_lookup_the_internet_failed_is_tried_again() -> None:
    state = _finding(CHOSEN)
    due = state.put(TransitionState(stage="due"))
    for failed in (OFFLINE, CUT):
        assert resolve_failed(state, failed) == Outcome(due, effects=(AGAIN,))
    gone = "the youtube source quit without an answer"
    writes = ("[Errno 32] Broken pipe", "[Errno 22] Invalid argument")
    for first in (SIMILAR, replace(SIMILAR, pinned=True)):
        state = _finding(first)
        due = state.put(TransitionState(stage="due"))
        for reason in (OFFLINE.reason, gone, *writes):
            failed = ResolveFailed(replace(RECOMMENDED, attempt=3), reason)
            assert resolve_failed(state, failed) == Outcome(due, effects=(AGAIN,))


def test_a_cancelled_lookup_resumes_if_the_first_entry_is_back() -> None:
    moved = replace(AFTER, pinned=True)
    ahead = _finding(SIMILAR).put(QueueState(items=(moved, SIMILAR)))
    cancelled = ResolveFailed(RECOMMENDED, "no longer requested")
    back = QueueState(items=(SIMILAR, moved))
    state = ahead.put(back)
    restarted = resolve_failed(state, cancelled)
    assert restarted == Outcome(state, effects=(RECOMMENDED,))
    for failure in (cancelled, DENIED):
        early = resolve_failed(ahead, failure)
        assert early == Outcome(ahead.put(TransitionState(stage="due")))
        assert next_changed(early.state.put(back), NextChanged()) == restarted
    assert next_changed(state, NextChanged()) == Outcome(state)
    planned = state.put(TransitionState(stage="planning", qid=SIMILAR.qid))
    assert resolve_failed(planned, cancelled) == Outcome(planned)
    idle, _ = stopped(state)
    other = state.put(PlaybackState(replace(ONE, ref=AFTER.ref), "playing"))
    paused = state.put(PlaybackState(ONE, "paused"))
    repeat = state.put(PlaybackState(ONE, "playing", repeat=True))
    for left in (idle, state.put(PlaybackState()), other, paused, repeat):
        released = resolve_failed(left, cancelled)
        assert released == Outcome(left.put(TransitionState()))
        assert next_changed(released.state, NextChanged()) == released
    displaced, _ = stopped(ahead)
    assert next_changed(displaced, NextChanged()) == Outcome(displaced)


def test_the_last_recommendation_is_tried_again_unless_moved() -> None:
    queued = ON_AIR.put(QueueState(items=(AFTER,)))
    left = queued.put(TransitionState(stage="due"))
    found = next_changed(left, NextChanged())
    lookup = replace(RECOMMENDED, ref=AFTER.ref)
    assert found.effects == (lookup,)
    refused = resolve_failed(found.state, replace(REFUSED, of=lookup))
    (again,) = refused.effects
    assert isinstance(again, Wait) and again.seconds == AGAIN.seconds
    assert refused == Outcome(left, effects=(again,))
    ended = Waited(again, "now")
    assert waited(refused.state, ended) == found
    moved = found.state.put(QueueState(items=(replace(AFTER, pinned=True), CHOSEN)))
    pinned = resolve_failed(moved, replace(REFUSED, of=lookup))
    assert pinned == Outcome(moved.put(left[TransitionState]))
    assert waited(pinned.state, ended) == Outcome(pinned.state)
    retry = deck_marked(deck_changed(left, MOVED).state, MARKED)
    (offline,) = resolve_failed(retry.state, replace(OFFLINE, of=lookup)).effects
    assert isinstance(offline, Wait) and offline.lane == again.lane
    assert waited(pinned.state, Waited(offline, "now")).effects == (lookup,)


def test_a_similar_entry_with_a_try_left_asks_it_and_waits_for_nothing() -> None:
    state, similar = _finding(SIMILAR), replace(LOOKUP, similar=True)
    left = replace(similar, attempt=2, until=15.0)
    for failed in (OFFLINE, REFUSED):
        tried = replace(failed, of=similar, again=left)
        assert resolve_failed(state, tried) == Outcome(state, reply_on=left)


def test_a_failed_lookup_keeps_the_transition_that_came_and_the_one_armed() -> None:
    finding = TransitionState(
        done=PLAN, stage="finding", qid="q20", armed=Armed(AFTER, PLAN)
    )
    state = _finding(CHOSEN).put(finding)
    due = replace(finding, stage="due", qid=None)
    assert resolve_failed(state, REFUSED) == Outcome(state.put(due))
