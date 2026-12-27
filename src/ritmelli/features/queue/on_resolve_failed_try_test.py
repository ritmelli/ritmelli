from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState, SimilarAsked
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_deck_failed_test import STOPPED
from ritmelli.features.queue.on_resolve_failed import resolve_failed
from ritmelli.features.queue.on_resolve_failed_test import DROPPED, LOADING, MOVED
from ritmelli.features.queue.on_waited_test import AGAIN
from ritmelli.features.queue.ops.passed_over import passed_over
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.ops.passed_during import passed_during
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Rejected, Result, State, message
from ritmelli.sources.effects import Resolve, ResolveFailed

OFFLINE = ResolveFailed(Resolve(DROPPED.ref, lane="deck.load"), "offline")
LINK = Track("youtube:https://soundcloud.com/artist/track", "Link")
LINK_ON_AIR = State().put(PlaybackState(LINK, "playing"))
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


def _passed(state: State, /) -> State:
    passed = passed_over(state)
    assert passed is not None
    return passed.state


def test_a_song_passed_over_while_a_link_played_counts_once_on_the_deck() -> None:
    passed = _passed(LINK_ON_AIR.put(QueueState(items=NEXT)))
    start = passed.put(SIMILAR[PlaybackState])
    second = resolve_failed(start, OFFLINE).state
    left = QueueState(items=NEXT[2:], played=(DROPPED.ref, NEXT[1].ref))
    autoplay = AutoplayState(refused=(NEXT[0].ref,), last_similar=NEXT[1].ref)
    after = start.put(left).put(autoplay)
    assert resolve_failed(second, OFFLINE) == waits(after, "Similar 3")


def test_songs_passed_over_count_no_more_once_a_song_with_no_video_plays() -> None:
    passed = _passed(_passed(LINK_ON_AIR.put(QueueState(items=NEXT))))
    count = passed_during(passed, Track("shelf:r1", "Record"), True)
    start = passed.put(TransitionState(passed=count)).put(SIMILAR[PlaybackState])
    deck = resolve_failed(start, OFFLINE).state[PlaybackState]
    assert deck.track is not None
    assert (deck.track.ref, deck.status) == (NEXT[2].ref, "loading")
