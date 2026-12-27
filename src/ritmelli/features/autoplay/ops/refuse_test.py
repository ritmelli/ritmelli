from dataclasses import replace

from ritmelli.features.autoplay.ops.refuse import refuse, refuse_with_songs
from ritmelli.features.autoplay.ops.swap_test import CLIP, HEAD, RECORD, SAVED
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack

COMMON = Entry("q1", "mock:one", "One")
SIMILAR = Entry("q2", "mock:two", "Two", similar=True)
REFUSED = Entry("q3", "mock:three", "Three", similar=True)


def test_a_common_entry_is_not_refused() -> None:
    assert refuse(State(), (COMMON,)) == State().put(AutoplayState())


def test_a_ref_already_refused_stays_once_and_a_new_one_goes_after_it() -> None:
    album = AlbumTrack("mock:album", "Two", None, None, None)
    rows = (VideoAlbumTrack("mock:two", album),)
    start = State().put(AutoplayState(refused=("mock:three",), looked_up=rows))
    refs = ("mock:three", "mock:two", "mock:album")
    refused = AutoplayState(refused=refs, looked_up=rows)
    assert refuse(start, (SIMILAR, REFUSED)) == State().put(refused)


def test_a_person_refusing_leaves_out_the_song_of_a_similar_entry_only() -> None:
    common = Entry("q4", "mock:four", "Aa - Bb")
    similar = Entry("q5", "mock:five", "Cc - Dd", similar=True)
    refused = AutoplayState(refused=("mock:five",), left_out_songs=("cc dd",))
    assert refuse_with_songs(State(), (common, similar)) == State().put(refused)


def test_saved_songs_taken_out_or_deleted_stay_out_by_their_videos() -> None:
    two = replace(RECORD, id="r2", youtube_id="Song0000002")
    second = replace(HEAD, qid="q2", ref="shelf:r2")
    both = SAVED.put(LibraryState(shelf=(RECORD, two)))
    out = refuse(both, (HEAD, COMMON, second))[AutoplayState].refused
    assert out == (CLIP, "youtube:Song0000002")
    assert refuse(State(), (HEAD,))[AutoplayState].refused == (CLIP,)
