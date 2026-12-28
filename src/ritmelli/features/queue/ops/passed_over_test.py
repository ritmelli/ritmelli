from dataclasses import replace

import pytest

from ritmelli.features.autoplay.state import AutoplayState, SimilarAsked
from ritmelli.features.library.ops.ref_by_id_test import LINK
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.record_track import record_track
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_deck_asked import deck_asked
from ritmelli.features.queue.on_resolve_failed import resolve_failed
from ritmelli.features.queue.on_resolve_failed_try_test import NEXT as REST
from ritmelli.features.queue.on_waited import waited
from ritmelli.features.queue.on_waited_test import AGAIN, ENDED, NEXT
from ritmelli.features.queue.ops.failed_in_a_row import failed_in_a_row
from ritmelli.features.queue.ops.forget import forget
from ritmelli.features.queue.ops.passed_over import passed_over
from ritmelli.features.queue.ops.retire_test import ONE, R1, SHELF, VIDEO
from ritmelli.features.queue.ops.went_ahead import went_ahead
from ritmelli.features.queue.state import DeckAsked, Entry, QueueState
from ritmelli.features.transition.state import NextChanged, PassedOver, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, ResolveFailed


def skipped(state: State) -> State:
    passed = passed_over(state)
    assert passed is not None
    return passed.state


SIMILAR = (Entry("q0", "youtube:similar0000", "Similar 0", similar=True), NEXT, *REST)
CHOSEN = Entry("q5", "youtube:chosen00001", "Chosen")
ON_AIR = SHELF.put(PlaybackState(record_track(SHELF, R1), "playing"))
QUEUED = ON_AIR.put(QueueState(items=SIMILAR))
PASTED = Track(LINK, "Link", 200.0)
LINK_ON_AIR = QUEUED.put(PlaybackState(PASTED, "playing"))
FAILED = LINK_ON_AIR.put(QueueState(SIMILAR[1:], played=(VIDEO, SIMILAR[0].ref)))
ONCE = skipped(QUEUED)
GONE = ONCE.put(LibraryState()).put(replace(ONCE[QueueState], played=(VIDEO,)))
PLAYING = skipped(FAILED)
REPLAY = deck_asked(PLAYING, DeckAsked(PASTED, 0.0, False)).state


def test_only_an_unpinned_recommendation_with_another_behind_it_can_leave() -> None:
    first, *_, last = SIMILAR
    pinned = replace(first, pinned=True)
    for items in ((first, CHOSEN), (CHOSEN, last), (pinned, last)):
        assert passed_over(ON_AIR.put(QueueState(items=items))) is None
    assert passed_over(QUEUED.put(PlaybackState())) is None
    trio, order = (first, CHOSEN, last), (last.qid, first.qid, CHOSEN.qid)
    queue = QueueState(trio, shuffle=True, built_order=order, played=(VIDEO,))
    left = replace(queue, items=(CHOSEN, last), built_order=(last.qid, CHOSEN.qid))
    after = ON_AIR.put(left).put(TransitionState(passed=PassedOver(VIDEO, 1)))
    after = after.put(AutoplayState(refused=(first.ref,)))
    asked = (SimilarAsked(), NextChanged())
    assert passed_over(ON_AIR.put(queue)) == Outcome(after, events=asked)


@pytest.mark.parametrize("case", ["deleted", "link", "after_failure"])
def test_a_skip_and_one_deck_refusal_advance_to_the_next_song(case: str) -> None:
    links = (PLAYING, REPLAY) if case == "after_failure" else (skipped(LINK_ON_AIR),)
    for state in (GONE, ONCE) if case == "deleted" else links:
        deck = went_ahead(state)
        assert deck and isinstance(deck.reply_on, Resolve)
        loading = deck.state
        if state is ONCE:
            loading = forget(loading.put(LibraryState()), ONE.ref)
        played = (VIDEO,) if case == "deleted" else state[QueueState].played
        assert loading[QueueState].played == played
        second = resolve_failed(loading, ResolveFailed(deck.reply_on, "403"))
        lookup = Resolve(state[QueueState].items[1].ref, lane="deck.load", similar=True)
        assert second.effects == (lookup,)
        third = resolve_failed(second.state, ResolveFailed(lookup, "403"))
        assert third.effects[-1] == AGAIN
        assert failed_in_a_row(waited(third.state, ENDED).state) == 2


def test_two_skips_during_a_link_and_one_deck_refusal_wait() -> None:
    twice = skipped(skipped(LINK_ON_AIR))
    assert passed_over(twice) is None
    deck = went_ahead(twice, "q2")
    assert deck and isinstance(deck.reply_on, Resolve)
    failed = resolve_failed(deck.state, ResolveFailed(deck.reply_on, "403"))
    assert failed.effects[-1] == AGAIN
