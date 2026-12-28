from dataclasses import replace

import pytest

from ritmelli.features.autoplay.state import AutoplayState, SimilarAsked
from ritmelli.features.library.ops.ref_by_id_test import LINK
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.record_track import record_track
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_resolve_failed import resolve_failed
from ritmelli.features.queue.on_resolve_failed_try_test import NEXT
from ritmelli.features.queue.on_waited_test import AGAIN
from ritmelli.features.queue.on_waited_test import NEXT as SECOND
from ritmelli.features.queue.ops.passed_over import passed_over
from ritmelli.features.queue.ops.retire_test import R1, SHELF, VIDEO
from ritmelli.features.queue.ops.went_ahead import went_ahead
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged, PassedOver, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, ResolveFailed


def skipped(state: State) -> State:
    passed = passed_over(state)
    assert passed is not None
    return passed.state


SIMILAR = (Entry("q0", "youtube:similar0000", "Similar 0", similar=True), SECOND, *NEXT)
CHOSEN = Entry("q5", "youtube:chosen00001", "Chosen")
DUE = TransitionState(stage="due")
ON_AIR = SHELF.put(PlaybackState(record_track(SHELF, R1), "playing")).put(DUE)
QUEUED = ON_AIR.put(QueueState(items=SIMILAR))
LINK_ON_AIR = QUEUED.put(PlaybackState(Track(LINK, "Link", 200.0), "playing"))
FAILED = LINK_ON_AIR.put(QueueState(SIMILAR[1:], played=(VIDEO, SIMILAR[0].ref)))
ONCE = skipped(QUEUED)
GONE = ONCE.put(LibraryState()).put(replace(ONCE[QueueState], played=(VIDEO,)))


def test_a_refused_similar_song_leaves_and_counts_for_the_song_on_air() -> None:
    order = ("q3", "q0", "q1", "q2", "q4")
    queue = QueueState(SIMILAR, shuffle=True, built_order=order, played=(VIDEO,))
    left = replace(queue, items=SIMILAR[1:], built_order=("q3", "q1", "q2", "q4"))
    after = ON_AIR.put(left).put(replace(DUE, passed=PassedOver(VIDEO, 1)))
    after = after.put(AutoplayState(refused=(SIMILAR[0].ref,)))
    asked = (SimilarAsked(), NextChanged())
    assert passed_over(ON_AIR.put(queue)) == Outcome(after, events=asked)


def test_only_an_unpinned_recommendation_with_another_behind_it_can_leave() -> None:
    first, *_, last = SIMILAR
    pinned = replace(first, pinned=True)
    for items in ((first, CHOSEN), (CHOSEN, last), (pinned, last)):
        assert passed_over(ON_AIR.put(QueueState(items=items))) is None
    assert passed_over(QUEUED.put(PlaybackState())) is None
    left = skipped(ON_AIR.put(QueueState(items=(first, CHOSEN, last))))
    assert left[QueueState].items == (CHOSEN, last)


@pytest.mark.parametrize(
    "state",
    [GONE, skipped(LINK_ON_AIR), skipped(FAILED)],
    ids=["deleted", "link", "after_failure"],
)
def test_a_skip_and_one_deck_refusal_advance_to_the_next_song(state: State) -> None:
    first, after = state[QueueState].items[:2]
    deck = went_ahead(state, first.qid)
    assert deck and isinstance(deck.reply_on, Resolve)
    assert deck.state[QueueState].played == state[QueueState].played
    second = resolve_failed(deck.state, ResolveFailed(deck.reply_on, "403"))
    lookup = Resolve(after.ref, lane="deck.load", similar=True)
    assert second.effects == (lookup,)
    third = resolve_failed(second.state, ResolveFailed(lookup, "403"))
    assert third.effects[-1] == AGAIN


def test_two_skips_during_a_link_and_one_deck_refusal_wait() -> None:
    twice = skipped(skipped(LINK_ON_AIR))
    assert passed_over(twice) is None
    deck = went_ahead(twice, "q2")
    assert deck and isinstance(deck.reply_on, Resolve)
    failure = ResolveFailed(deck.reply_on, "HTTP Error 403")
    assert resolve_failed(deck.state, failure).effects[-1] == AGAIN
