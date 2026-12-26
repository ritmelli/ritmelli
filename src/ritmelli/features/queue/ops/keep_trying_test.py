from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_deck_failed_test import MOVED
from ritmelli.features.queue.on_similar_ordered_after_end_test import entry
from ritmelli.features.queue.ops.keep_trying import keep_trying
from ritmelli.features.queue.ops.stream_failed_test import DROPPED, LOADING, VIDEO
from ritmelli.features.queue.state import Entry, QueueState, Waiting
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Message, Outcome, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import FindAudio

DOWN = "<urlopen error [Errno 11001] getaddrinfo failed>"
AGAIN = (Wait(2.0, lane="deck.load"),)
ONE = Track("mock:one", "One")
SIMILAR = entry("q1", "similar0001")
MINE = Entry("q2", "youtube:queued00001", "Mine")
OTHER = Entry("q4", "youtube:queued00002", "Other")
SAVED = Entry("q3", "shelf:r1", "Saved")
RETRYING = QueueState(retrying=VIDEO, retries=1)
WAITS = Waiting(DROPPED, 200.0, 1)
PAUSED = replace(LOADING, status="paused")
PLACED = Waiting(Track(MINE.ref, "Mine"), 0.0, entry=MINE)
SOUGHT = PlaybackState(PLACED.track, "loading", anchor=Anchor(0, 30.0), starting=True)


def test_the_dropped_song_waits_at_its_second_when_nothing_can_play() -> None:
    failed = replace(LOADING, error=Message("queue.empty", {}, ""), load_sent=True)
    for items, deck, closing in (
        ((), failed, False),
        ((MINE, SIMILAR), LOADING, False),
        ((SIMILAR,), replace(LOADING, repeat=True), False),
        ((SIMILAR,), LOADING, True),
        ((SAVED,), PAUSED, False),
    ):
        start = State().put(WindowState(closing=closing)).put(deck)
        done = keep_trying(start.put(replace(RETRYING, items=items)), DOWN)
        kept = start.put(replace(deck, error=None, load_sent=False))
        kept = kept.put(QueueState(items=items, waiting=WAITS))
        assert done == Outcome(kept, effects=() if deck == PAUSED else AGAIN)
    for start in (State().put(LOADING), State().put(RETRYING)):
        assert keep_trying(start, DOWN) is None
    assert keep_trying(State().put(RETRYING).put(LOADING), "not a bot") is None


def test_a_recommendation_that_fails_leaves_all_but_the_wait_as_before() -> None:
    link = Track("youtube:https://a.example/live", "Link", 300.0)
    for song in (DROPPED, link, replace(link, video="linked00001")):
        queue = QueueState((SIMILAR, MINE), (ONE,), played=("youtube:before00001",))
        start = State().put(AutoplayState()).put(replace(LOADING, track=song))
        retrying = replace(queue, retrying=song.ref, retries=1)
        tried = keep_trying(start.put(retrying), DOWN)
        assert tried is not None and tried.events == MOVED
        assert tried.effects == (Resolve(SIMILAR.ref, lane="deck.load", similar=True),)
        after = start.put(replace(queue, waiting=replace(WAITS, track=song)))
        waited = keep_trying(tried.state, DOWN)
        assert waited == Outcome(after, effects=AGAIN, events=MOVED)
        deck, left = tried.state[PlaybackState], tried.state[QueueState]
        held = tried.state.put(replace(deck, status="paused"))
        deleted = keep_trying(held.put(replace(left, history=(ONE,))), DOWN)
        on_pause = after.put(replace(PAUSED, track=song))
        assert deleted == Outcome(on_pause, events=MOVED)


def test_a_saved_song_goes_in_ahead_and_a_queued_one_waits_in_the_queue() -> None:
    queue = replace(RETRYING, items=(MINE, SAVED))
    went = keep_trying(State().put(queue).put(LOADING), DOWN)
    assert went is not None and went.effects == (FindAudio("r1", lane="deck.load"),)
    left = QueueState(items=(MINE,), history=(DROPPED,), played=(VIDEO,))
    assert went.state[QueueState] == left
    alone = State().put(SOUGHT).put(QueueState(items=(SIMILAR,), waiting=PLACED))
    held = replace(PLACED, seconds=30.0, tries=1)
    waiting = QueueState(items=(SIMILAR,), waiting=held)
    assert keep_trying(alone, DOWN) == Outcome(alone.put(waiting), effects=AGAIN)
    both = replace(waiting, items=(OTHER, SAVED))
    went = keep_trying(alone.put(both), DOWN)
    assert went is not None
    assert went.state[QueueState] == QueueState(items=(MINE, OTHER))
