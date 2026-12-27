from ritmelli.features.autoplay.ops.next_hour import left_to_add, next_hour, places
from ritmelli.features.autoplay.ops.swap_test import CASED, CLIP, HEAD, SAVED
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack, Hit, Similar

CAND = Similar(Hit("youtube:cand0000001", "Cand", 200.0, "Artist", None), "song")


def test_a_similar_entry_gets_the_seed_title_from_autoplay_state() -> None:
    seeded = State().put(AutoplayState(found=(CAND,), seed_title="Song A"))
    unseeded = State().put(AutoplayState(found=(CAND,)))
    assert [left_to_add(each)[0].seed_title for each in (seeded, unseeded)] == [
        "Song A",
        None,
    ]


def test_a_saved_song_keeps_its_place_in_the_list() -> None:
    rows = ((CASED.ref, "Cased"), (CLIP, "Clip"))
    clips = (Similar(Hit(*row, 200.0, None, None), "video") for row in rows)
    first = Entry("q2", CAND.hit.ref, "Cand", 200.0, "Artist", similar=True)
    queue = (HEAD, first, CASED)
    state = SAVED.put(QueueState(items=queue))
    listed = state.put(AutoplayState(found=(CAND, *clips)))
    assert next_hour(listed, queue, 5) == [first, CASED, HEAD]


def test_a_song_looked_up_for_a_mix_enters_as_itself_or_not_at_all() -> None:
    other = AlbumTrack("youtube:other000001", "Other", "Artist", None, 240.0)
    looked_up = (VideoAlbumTrack(CAND.hit.ref, other),)
    found = (CAND, Similar(Hit(other.ref, "Other", 240.0, None, None), "song"))
    listed = State().put(AutoplayState(found=found, looked_up=looked_up))
    assert [each.ref for each in left_to_add(listed)] == [CAND.hit.ref]
    assert places(listed) == {CAND.hit.ref: 0, other.ref: 0}
    assert left_to_add(listed.put(QueueState(played=(other.ref,)))) == []


def test_a_saved_song_of_a_mix_that_left_the_queue_comes_back_as_itself() -> None:
    album = AlbumTrack("youtube:album000001", "Album", "Artist", None, 238.0)
    row = Similar(Hit(CLIP, "Clip", 200.0, None, None), None)
    looked_up = (VideoAlbumTrack(CLIP, album),)
    mix = AutoplayState(found=(row,), looked_up=looked_up)
    starts = (State(), SAVED.put(QueueState()))
    entered = [left_to_add(each.put(mix)) for each in starts]
    assert [[each.ref for each in new] for new in entered] == [[album.ref], [CLIP]]
