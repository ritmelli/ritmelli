from dataclasses import replace

from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import Resolve, ResolveFailed

SIMILAR = Entry("q20", "youtube:similar0002", "Two", similar=True)
CHOSEN = replace(SIMILAR, similar=False)
MOVED = replace(SIMILAR, pinned=True)
AFTER = Entry("q21", "youtube:similar0003", "Three", similar=True)
LOOKUP = Resolve(SIMILAR.ref, lane="transition.next")
REFUSED = ResolveFailed(LOOKUP, "Video unavailable. This video is not available")
OFFLINE = ResolveFailed(LOOKUP, "<urlopen error [Errno 11001] getaddrinfo failed>")
CUT = ResolveFailed(LOOKUP, "('Connection aborted.', RemoteDisconnected())")
AGAIN = Wait(20.0, lane="transition.again:q20")


def _finding(first: Entry) -> State:
    queue = QueueState(items=(first, AFTER))
    return State().put(queue).put(TransitionState(stage="finding", qid="q20"))


def test_the_entry_whose_lookup_the_internet_failed_is_tried_again() -> None:
    for first in (SIMILAR, CHOSEN, MOVED):
        state = _finding(first)
        due = state.put(TransitionState(stage="due"))
        for failed in (OFFLINE, CUT):
            assert resolve_failed(state, failed) == Outcome(due, effects=(AGAIN,))


def test_an_entry_that_the_source_refuses_stays_until_its_turn() -> None:
    for first in (SIMILAR, CHOSEN, MOVED):
        state = _finding(first)
        due = state.put(TransitionState(stage="due"))
        assert resolve_failed(state, REFUSED) == Outcome(due)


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
