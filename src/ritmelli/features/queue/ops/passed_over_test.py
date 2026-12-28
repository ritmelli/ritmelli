from dataclasses import replace

import pytest

from ritmelli.features.autoplay.state import AutoplayState, SimilarAsked
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_resolve_failed import resolve_failed
from ritmelli.features.queue.on_resolve_failed_try_test import NEXT
from ritmelli.features.queue.on_waited_test import AGAIN
from ritmelli.features.queue.ops.passed_over import passed_over
from ritmelli.features.queue.ops.retire_test import ONE, SHELF, VIDEO
from ritmelli.features.queue.play_queued import PlayQueued
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.ops.passed_during import passed_during
from ritmelli.features.transition.state import NextChanged, PassedOver, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, ResolveFailed
from ritmelli.testing import run

SIMILAR = (
    Entry("q0", "youtube:similar0000", "Similar 0", similar=True),
    Entry("q1", "youtube:similar0001", "Similar 1", similar=True),
    *NEXT,
)
CHOSEN = Entry("q5", "youtube:chosen00001", "Chosen")
DUE = TransitionState(stage="due")
ON_AIR = SHELF.put(PlaybackState(ONE, "playing")).put(DUE)
QUEUED = ON_AIR.put(QueueState(items=SIMILAR))
LINK = Track("youtube:https://soundcloud.com/artist/track", "Link")
LINK_ON_AIR = QUEUED.put(PlaybackState(LINK, "playing"))


def test_a_refused_similar_song_leaves_and_counts_for_the_song_on_air() -> None:
    order = ("q3", "q0", "q1", "q2", "q4")
    queue = QueueState(SIMILAR, shuffle=True, built_order=order, played=(VIDEO,))
    left = replace(queue, items=SIMILAR[1:], built_order=("q3", "q1", "q2", "q4"))
    after = ON_AIR.put(left).put(replace(DUE, passed=PassedOver(VIDEO, 1)))
    after = after.put(AutoplayState(refused=(SIMILAR[0].ref,)))
    asked = (SimilarAsked(), NextChanged())
    assert passed_over(ON_AIR.put(queue)) == Outcome(after, events=asked)


def skipped(state: State) -> State:
    passed = passed_over(state)
    assert passed is not None
    return passed.state


def test_only_an_unpinned_recommendation_with_another_behind_it_can_leave() -> None:
    first, *_, last = SIMILAR
    pinned = replace(first, pinned=True)
    for items in ((first, CHOSEN), (CHOSEN, last), (pinned, last)):
        assert passed_over(ON_AIR.put(QueueState(items=items))) is None
    assert passed_over(QUEUED.put(PlaybackState())) is None
    left = skipped(ON_AIR.put(QueueState(items=(first, CHOSEN, last))))
    assert left[QueueState].items == (CHOSEN, last)


def deleted(state: State) -> State:
    return state.put(LibraryState()).put(replace(state[QueueState], played=(VIDEO,)))


@pytest.mark.parametrize("state", [deleted(skipped(QUEUED)), skipped(LINK_ON_AIR)])
def test_a_skip_and_one_deck_refusal_advance_after_deletion(state: State) -> None:
    deck = run(state, PlayQueued("q1"))
    assert isinstance(deck.reply_on, Resolve)
    second = resolve_failed(deck.state, ResolveFailed(deck.reply_on, "403"))
    lookup = Resolve(NEXT[0].ref, lane="deck.load", similar=True)
    assert second.effects == (lookup,)
    third = resolve_failed(second.state, ResolveFailed(lookup, "403"))
    assert third.effects[-1] == AGAIN


def test_two_skips_during_a_link_count_until_another_record_plays() -> None:
    twice = skipped(skipped(LINK_ON_AIR))
    assert passed_over(twice) is None
    deck = run(twice, PlayQueued("q2"))
    assert isinstance(deck.reply_on, Resolve)
    failure = ResolveFailed(deck.reply_on, "HTTP Error 403")
    assert resolve_failed(deck.state, failure).effects[-1] == AGAIN
    count = passed_during(twice, Track("shelf:other", "Record"), True)
    start = deck.state.put(TransitionState(passed=count))
    assert resolve_failed(start, failure).effects == (
        Resolve(NEXT[1].ref, lane="deck.load", similar=True),
    )
