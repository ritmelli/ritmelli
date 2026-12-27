from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_resolve_failed import resolve_failed
from ritmelli.features.queue.on_resolve_failed_test import DROPPED
from ritmelli.features.queue.on_resolve_failed_try_test import (
    NEXT,
    OFFLINE,
    SIMILAR,
    waits,
)
from ritmelli.features.queue.ops.passed_over_test import skipped
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.passed_during import passed_during
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State

LINK = Track("youtube:https://soundcloud.com/artist/track", "Link")
LINK_ON_AIR = State().put(PlaybackState(LINK, "playing"))


def test_a_song_passed_over_while_a_link_played_counts_once_on_the_deck() -> None:
    passed = skipped(LINK_ON_AIR.put(QueueState(items=NEXT)))
    start = passed.put(SIMILAR[PlaybackState])
    second = resolve_failed(start, OFFLINE).state
    left = QueueState(items=NEXT[2:], played=(DROPPED.ref, NEXT[1].ref))
    autoplay = AutoplayState(refused=(NEXT[0].ref,), last_similar=NEXT[1].ref)
    after = start.put(left).put(autoplay)
    assert resolve_failed(second, OFFLINE) == waits(after, "Similar 3")


def test_songs_passed_over_count_no_more_once_a_song_with_no_video_plays() -> None:
    passed = skipped(skipped(LINK_ON_AIR.put(QueueState(items=NEXT))))
    failed = passed.put(SIMILAR[PlaybackState])
    left = QueueState(items=NEXT[2:], played=(DROPPED.ref,))
    assert resolve_failed(failed, OFFLINE) == waits(passed.put(left), "Dropped")
    count = passed_during(passed, Track("shelf:r1", "Record"), True)
    start = passed.put(TransitionState(passed=count)).put(SIMILAR[PlaybackState])
    deck = resolve_failed(start, OFFLINE).state[PlaybackState]
    assert deck.track is not None
    assert (deck.track.ref, deck.status) == (NEXT[2].ref, "loading")
