from dataclasses import replace

from ritmelli.features.autoplay.state import SimilarAsked
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.passed_over import passed_over
from ritmelli.features.queue.ops.retire_test import ONE, SHELF, VIDEO
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged, PassedOver, TransitionState
from ritmelli.kernel import Outcome

LINK = "youtube:https://www.youtube.com/live/SimilarAAAA"
SIMILAR = (
    Entry("q0", LINK, "Similar 0", similar=True, video="SimilarAAAA"),
    Entry("q1", "youtube:similar0001", "Similar 1", similar=True),
    Entry("q2", "youtube:similar0002", "Similar 2", similar=True),
    Entry("q3", "youtube:similar0003", "Similar 3", similar=True),
)
CHOSEN = Entry("q4", "youtube:chosen00001", "Chosen")
DUE = TransitionState(stage="due")
ON_AIR = SHELF.put(PlaybackState(ONE, "playing")).put(DUE)


def test_a_refused_similar_song_leaves_and_counts_for_the_song_on_air() -> None:
    order = ("q3", "q0", "q1", "q2")
    queue = QueueState(items=SIMILAR, shuffle=True, built_order=order)
    left = replace(
        queue,
        items=SIMILAR[1:],
        built_order=("q3", "q1", "q2"),
        played=("youtube:SimilarAAAA",),
    )
    after = ON_AIR.put(left).put(replace(DUE, passed=PassedOver(VIDEO, 1)))
    asked = (SimilarAsked(), NextChanged())
    assert passed_over(ON_AIR.put(queue)) == Outcome(after, events=asked)


def test_the_third_song_refused_while_one_song_plays_stays() -> None:
    state = ON_AIR.put(QueueState(items=SIMILAR))
    for count, left in enumerate((SIMILAR[1:], SIMILAR[2:]), 1):
        passed = passed_over(state)
        assert passed is not None
        state = passed.state
        assert state[QueueState].items == left
        assert state[TransitionState].passed == PassedOver(VIDEO, count)
    assert passed_over(state) is None


def test_the_last_similar_song_stays_also_with_a_chosen_one_behind_it() -> None:
    first, *_, last = SIMILAR
    for items in ((first,), (first, CHOSEN)):
        assert passed_over(ON_AIR.put(QueueState(items=items))) is None
    passed = passed_over(ON_AIR.put(QueueState(items=(first, CHOSEN, last))))
    assert passed is not None
    assert passed.state[QueueState].items == (CHOSEN, last)


def test_a_song_a_person_put_there_stays_and_so_does_one_with_no_song_on_air() -> None:
    for first in (CHOSEN, replace(SIMILAR[0], pinned=True)):
        assert passed_over(ON_AIR.put(QueueState(items=(first, *SIMILAR)))) is None
    stopped = ON_AIR.put(PlaybackState()).put(QueueState(items=SIMILAR))
    assert passed_over(stopped) is None


def test_a_pasted_link_on_air_counts_as_the_video_its_stream_gave() -> None:
    link = "youtube:https://www.youtube.com/live/abcdefghijk"
    live = PlaybackState(Track(link, "Live", video="abcdefghijk"), "playing")
    passed = passed_over(ON_AIR.put(live).put(QueueState(items=SIMILAR)))
    assert passed is not None
    assert passed.state[TransitionState].passed == PassedOver(VIDEO, 1)
