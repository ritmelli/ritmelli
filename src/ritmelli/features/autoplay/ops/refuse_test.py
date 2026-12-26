from ritmelli.features.autoplay.ops.refuse import refuse, refuse_with_songs
from ritmelli.features.autoplay.ops.swap_test import CLIP, HEAD, QUEUED, SAVED
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State

COMMON = Entry("q1", "mock:one", "One")
SIMILAR = Entry("q2", "mock:two", "Two", similar=True)
REFUSED = Entry("q3", "mock:three", "Three", similar=True)


def test_a_common_entry_is_not_refused() -> None:
    assert refuse(State(), (COMMON,)) == State().put(AutoplayState())


def test_a_ref_already_refused_stays_once_and_a_new_one_goes_after_it() -> None:
    start = State().put(AutoplayState(refused=("mock:three",)))
    refused = AutoplayState(refused=("mock:three", "mock:two"))
    assert refuse(start, (SIMILAR, REFUSED)) == State().put(refused)


def test_a_person_refusing_leaves_out_the_song_of_a_similar_entry_only() -> None:
    common = Entry("q4", "mock:four", "Aa - Bb")
    similar = Entry("q5", "mock:five", "Cc - Dd", similar=True)
    refused = AutoplayState(refused=("mock:five",), left_out_songs=("cc dd",))
    assert refuse_with_songs(State(), (common, similar)) == State().put(refused)


def test_a_saved_song_taken_out_or_deleted_stays_out_by_its_video() -> None:
    for state in (SAVED, QUEUED):
        assert refuse(state, (HEAD,))[AutoplayState].refused == (CLIP,)
