from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState, SimilarAsked
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.passed_over import passed_over
from ritmelli.features.queue.ops.retire_test import ONE, SHELF, VIDEO
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged, PassedOver, TransitionState
from ritmelli.kernel import Outcome, State

SIMILAR = tuple(
    Entry(f"q{n}", f"youtube:similar000{n}", f"Similar {n}", similar=True)
    for n in range(5)
)
CHOSEN = Entry("q5", "youtube:chosen00001", "Chosen")
DUE = TransitionState(stage="due")
ON_AIR = SHELF.put(PlaybackState(ONE, "playing")).put(DUE)


def test_a_refused_similar_song_leaves_and_counts_for_the_song_on_air() -> None:
    order = ("q3", "q0", "q1", "q2", "q4")
    queue = QueueState(SIMILAR, shuffle=True, built_order=order, played=(VIDEO,))
    left = replace(queue, items=SIMILAR[1:], built_order=("q3", "q1", "q2", "q4"))
    after = ON_AIR.put(left).put(replace(DUE, passed=PassedOver(ONE.ref, 1)))
    after = after.put(AutoplayState(refused=(SIMILAR[0].ref,)))
    asked = (SimilarAsked(), NextChanged())
    assert passed_over(ON_AIR.put(queue)) == Outcome(after, events=asked)


def skipped(state: State) -> State:
    passed = passed_over(state)
    assert passed is not None
    return passed.state


def test_the_third_song_refused_while_one_song_plays_stays() -> None:
    state = ON_AIR.put(QueueState(items=SIMILAR))
    for count in (1, 2):
        state = skipped(state)
        assert state[QueueState].items == SIMILAR[count:]
        assert state[TransitionState].passed == PassedOver(ONE.ref, count)
    assert passed_over(state) is None


def test_the_last_similar_song_stays_also_with_a_chosen_one_behind_it() -> None:
    first, *_, last = SIMILAR
    assert passed_over(ON_AIR.put(QueueState(items=(first, CHOSEN)))) is None
    left = skipped(ON_AIR.put(QueueState(items=(first, CHOSEN, last))))
    assert left[QueueState].items == (CHOSEN, last)


def test_a_song_a_person_put_there_stays_and_so_does_one_with_no_song_on_air() -> None:
    for first in (CHOSEN, replace(SIMILAR[0], pinned=True)):
        assert passed_over(ON_AIR.put(QueueState(items=(first, *SIMILAR)))) is None
    stopped = ON_AIR.put(PlaybackState()).put(QueueState(items=SIMILAR))
    assert passed_over(stopped) is None


def test_a_pasted_link_on_air_counts_as_the_video_its_stream_gave() -> None:
    link = "youtube:https://www.youtube.com/live/abcdefghijk"
    live = PlaybackState(Track(link, "Live", video="abcdefghijk"), "playing")
    left = skipped(ON_AIR.put(live).put(QueueState(items=SIMILAR)))
    assert left[TransitionState].passed == PassedOver(VIDEO, 1)
