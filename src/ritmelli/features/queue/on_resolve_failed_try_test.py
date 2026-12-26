from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState, SimilarAsked
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_deck_failed_test import STOPPED
from ritmelli.features.queue.on_resolve_failed import resolve_failed
from ritmelli.features.queue.on_resolve_failed_test import DROPPED, LOADING, MOVED
from ritmelli.features.queue.on_waited_test import AGAIN
from ritmelli.features.queue.state import Entry, QueueState, Waiting
from ritmelli.kernel import Outcome, Rejected, Result, State, message
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import Resolve, ResolveFailed

OFFLINE = ResolveFailed(Resolve(DROPPED.ref, lane="deck.load"), "offline")
SIMILAR = State().put(replace(LOADING, track=replace(DROPPED, similar=True)))
NEXT = tuple(
    Entry(f"q{n}", f"youtube:similar000{n}", f"Similar {n}", similar=True)
    for n in (2, 3, 4)
)


def waits(state: State, title: str, /) -> Outcome[Result]:
    why = {"title": title, "detail": "offline"}
    said = message("ritmelli.features.queue", "queue.play_failed", **why)
    return Outcome(
        state.put(PlaybackState(error=said)),
        effects=(*STOPPED, AGAIN),
        events=(*MOVED, SimilarAsked()),
        rejected=Rejected("queue.play_failed", **why),
    )


def test_a_failed_try_with_another_left_asks_it_on_the_lane_and_keeps_the_reply() -> (
    None
):
    start = State().put(PlaybackState(Track("youtube:aaaaaaaaaaa", "One"), "loading"))
    first = Resolve("youtube:aaaaaaaaaaa", lane="deck.load")
    again = Resolve(first.ref, 2, 15.0, lane=first.lane)
    tried = ResolveFailed(first, "the youtube source quit without an answer", again)
    assert resolve_failed(start, tried) == Outcome(start, reply_on=again)


def test_the_third_similar_track_that_fails_in_a_row_stops_the_deck_and_waits() -> None:
    one = Track("mock:one", "One")
    start = SIMILAR.put(QueueState(items=NEXT, history=(one,)))
    first = resolve_failed(start, OFFLINE).state
    second = resolve_failed(first, OFFLINE).state
    played = (DROPPED.ref, NEXT[0].ref, NEXT[1].ref)
    left = QueueState(items=NEXT[2:], history=(one,), played=played)
    after = State().put(left).put(AutoplayState(last_similar=NEXT[1].ref))
    assert resolve_failed(second, OFFLINE) == waits(after, "Similar 3")


def test_the_waits_double_up_to_the_longest_and_then_the_app_gives_up() -> None:
    late = replace(OFFLINE, reason="the youtube source didn't answer in 15 s")
    queue, waiting = QueueState(items=NEXT), Waiting(DROPPED, 200.0, 1)
    start = State().put(LOADING).put(replace(queue, waiting=waiting))
    tried = resolve_failed(start, late)
    seconds = list[float]()
    while tried.rejected is None:
        [again] = tried.effects
        assert isinstance(again, Wait)
        seconds.append(again.seconds)
        start, tried = tried.state, resolve_failed(tried.state, late)
    assert seconds == [4.0, 8.0, 16.0, *[30.0] * 19]
    assert tried.effects == (*STOPPED, AGAIN)
    left = replace(queue, history=(DROPPED,), played=(DROPPED.ref,))
    assert tried.state[QueueState] == left
    for quiet in (AutoplayState(on=False), replace(LOADING, status="paused")):
        assert resolve_failed(start.put(quiet), late).effects == STOPPED
    placed = Entry("q1", DROPPED.ref, "Dropped")
    mine = replace(queue, waiting=replace(waiting, tries=23, entry=placed))
    assert resolve_failed(start.put(mine), late).state == tried.state
    similar = replace(waiting, tries=23, entry=replace(placed, similar=True))
    done = resolve_failed(start.put(replace(queue, waiting=similar)), late)
    assert done.state[QueueState] == queue


def test_a_queued_song_refused_after_a_wait_leaves_the_queue_as_it_is() -> None:
    waiting = Waiting(DROPPED, 200.0, 1, replace(NEXT[0], similar=False))
    queue = QueueState(items=NEXT, retrying=DROPPED.ref, waiting=waiting)
    refused = replace(OFFLINE, reason="HTTP Error 403")
    failed = resolve_failed(State().put(LOADING).put(queue), refused)
    assert (failed.effects, failed.events) == (STOPPED, MOVED)
    assert failed.state[QueueState] == QueueState(items=NEXT)
    assert AutoplayState not in failed.state.slices


def test_a_similar_track_that_fails_with_nothing_after_it_waits_from_the_first() -> (
    None
):
    left = State().put(QueueState(played=(DROPPED.ref,)))
    assert resolve_failed(SIMILAR, OFFLINE) == waits(left, "Dropped")


def test_the_track_tried_after_the_wait_waits_again_when_it_fails() -> None:
    before = tuple(f"youtube:failed0000{n}" for n in (1, 2, 3))
    start = SIMILAR.put(QueueState(items=NEXT, played=before))
    left = State().put(QueueState(items=NEXT, played=(*before, DROPPED.ref)))
    assert resolve_failed(start, OFFLINE) == waits(left, "Dropped")
