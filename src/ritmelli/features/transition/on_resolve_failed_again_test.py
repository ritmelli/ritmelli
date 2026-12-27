from dataclasses import replace
from unittest.mock import patch

from ritmelli.features.autoplay.state import SimilarAsked
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import ONE, PLAN
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import Resolve, ResolveFailed

SIMILAR = Entry("q20", "youtube:similar0002", "Two", similar=True)
CHOSEN = replace(SIMILAR, similar=False)
MOVED = replace(SIMILAR, pinned=True)
AFTER = Entry("q21", "youtube:similar0003", "Three", similar=True)
LOOKUP = Resolve(SIMILAR.ref, lane="transition.next")
REFUSED = ResolveFailed(LOOKUP, "Video unavailable. This video is not available")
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
    similar = _finding(SIMILAR)
    assert resolve_failed(similar, OFFLINE).effects == (AGAIN,)


def test_a_cancelled_lookup_resumes_if_the_first_entry_is_back() -> None:
    moved = replace(AFTER, pinned=True)
    ahead = _finding(SIMILAR).put(QueueState(items=(moved, SIMILAR)))
    lookup = replace(LOOKUP, similar=True, on_air=ONE.ref)
    cancelled = ResolveFailed(lookup, "no longer requested")
    assert resolve_failed(ahead, cancelled) == Outcome(ahead)
    state = ahead.put(QueueState(items=(SIMILAR, moved)))
    assert next_changed(state, NextChanged()) == Outcome(state)
    assert resolve_failed(state, cancelled) == Outcome(state, effects=(lookup,))
    planned = state.put(TransitionState(stage="planning", qid=SIMILAR.qid))
    assert resolve_failed(planned, cancelled) == Outcome(planned)


def test_a_refused_entry_that_a_person_put_there_stays_until_its_turn() -> None:
    for first in (CHOSEN, MOVED):
        state = _finding(first)
        due = state.put(TransitionState(stage="due"))
        assert resolve_failed(state, REFUSED) == Outcome(due)


def test_a_refused_similar_entry_leaves_the_last_one_is_tried_again() -> None:
    with patch("ritmelli.features.transition.ops.try_again.Wait", wraps=Wait) as wait:
        skipped = resolve_failed(_finding(SIMILAR), REFUSED)
    wait.assert_not_called()
    assert skipped.events == (SimilarAsked(), NextChanged())
    left = skipped.state
    assert left[QueueState].items == (AFTER,)
    found = next_changed(left, NextChanged())
    lookup = replace(LOOKUP, ref=AFTER.ref, similar=True, on_air=ONE.ref)
    assert found.effects == (lookup,)
    refused = resolve_failed(found.state, replace(REFUSED, of=lookup))
    (again,) = refused.effects
    assert isinstance(again, Wait) and again.seconds == AGAIN.seconds
    assert refused == Outcome(left, effects=(again,))
    ended = Waited(again, "now")
    assert waited(refused.state, ended) == found
    moved = found.state.put(QueueState(items=(replace(AFTER, pinned=True), CHOSEN)))
    pinned = resolve_failed(moved, replace(REFUSED, of=lookup))
    assert pinned.effects == ()
    assert waited(pinned.state, ended) == Outcome(pinned.state)
    offline = replace(AGAIN, lane="transition.again:mock:one q21 youtube:similar0003")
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
