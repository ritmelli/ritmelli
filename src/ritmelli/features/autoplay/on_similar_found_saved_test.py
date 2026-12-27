from dataclasses import replace

from ritmelli.features.autoplay.on_album_track_found import swap_for_album_track
from ritmelli.features.autoplay.on_album_track_found_test import ALBUM, CHOSEN
from ritmelli.features.autoplay.on_similar_found import similar_found
from ritmelli.features.autoplay.on_similar_found_test import ASKED, similar
from ritmelli.features.autoplay.ops.next_hour import left_to_add
from ritmelli.features.autoplay.ops.refuse import refuse_with_songs
from ritmelli.features.autoplay.ops.swap_test import CLIP, SAVED
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import (
    AlbumTrack,
    AlbumTrackFound,
    FindAlbumTrack,
    Hit,
    Similar,
    SimilarFound,
)

MIX = Similar(Hit(CLIP, "One", 200.0, "Artist - Topic", None), None)
LOOKUP = FindAlbumTrack(MIX.hit, None)
ANSWER = AlbumTrackFound(LOOKUP, AlbumTrack(ALBUM, "One", "Artist", None, 200.0))
SONG = Similar(replace(MIX.hit, ref=ALBUM, channel="Artist"), "song")
THIRD = Similar(replace(SONG.hit, ref="youtube:third000001"), "song")
OTHER = similar("other000001")


def test_a_new_list_keeps_the_row_of_a_saved_song_of_the_queue() -> None:
    clip, song = similar("Clip0000001", "video"), similar("song0000001")
    cased = similar("clip0000001", "video")
    out = AutoplayState(refused=(cased.hit.ref,), found_of=ASKED.ref)
    listed = SAVED.put(replace(out, found=(cased, clip)))
    after = similar_found(listed, SimilarFound(ASKED, (song,))).state
    assert after[AutoplayState].found == (clip, song)


def radio(state: State, number: int, *rows: Similar) -> State:
    seed = Track(f"youtube:seed{number:07d}", "Next")
    found = SimilarFound(replace(ASKED, ref=seed.ref), rows)
    return similar_found(follow(state, seed), found).state


def test_a_saved_mix_entry_keeps_its_recording_and_leaves_out_its_album_track() -> None:
    listed = similar_found(SAVED.put(QueueState()), SimilarFound(ASKED, (MIX,)))
    assert listed.effects == (LOOKUP,)
    (entry,) = listed.state[QueueState].items
    kept = swap_for_album_track(listed.state, ANSWER).state
    assert kept[QueueState].items == (entry,)
    moved = kept.put(QueueState(items=(replace(entry, pinned=True),)))
    assert follow(moved, Track(ALBUM, "One"))[QueueState].items == ()

    both = radio(moved, 2, THIRD, OTHER)
    pin, clean = both[QueueState].items
    assert (pin.ref, clean.ref) == (CLIP, OTHER.hit.ref)
    after = refuse_with_songs(both.put(QueueState(items=(clean,))), (pin,))
    assert left_to_add(after) == []

    removed = refuse_with_songs(listed.state.put(QueueState()), (entry,))
    late = swap_for_album_track(removed, ANSWER).state
    upload = replace(THIRD.hit, channel="Artist Official Channel")
    match = replace(ANSWER, of=FindAlbumTrack(upload, None))
    queue = QueueState((CHOSEN,), shuffle=True, built_order=("q1",), next_qid=2)
    more = tuple(similar(f"other{n:06d}") for n in range(5))
    for start in (late, after):
        second = radio(start.put(queue), 3, MIX, SONG, Similar(upload, None), *more)
        candidate = second[QueueState].items[1]
        assert candidate.ref == upload.ref
        gone = radio(second, 4)
        assert swap_for_album_track(gone, match).state[QueueState].items == (CHOSEN,)
        left = swap_for_album_track(second, match).state[QueueState]
        assert [e.ref for e in left.items] == [CHOSEN.ref, *(r.hit.ref for r in more)]
        assert left.built_order == tuple(e.qid for e in left.items)
        pinned = replace(candidate, pinned=True)
        fixed = second.put(QueueState(items=(pinned,)))
        assert swap_for_album_track(fixed, match).state[QueueState].items[0] == pinned

    copy = Similar(replace(MIX.hit, ref="youtube:copy0000001"), None)
    once = radio(kept, 2, MIX, replace(THIRD, kind=None), copy)
    assert [each.ref for each in once[QueueState].items] == [CLIP]
    assert left_to_add(once) == []
    offered = radio(kept, 2, THIRD)
    refused = refuse_with_songs(offered.put(QueueState()), offered[QueueState].items)
    refilled = radio(refused, 3, MIX, replace(OTHER, kind=None))
    assert [each.ref for each in refilled[QueueState].items] == [OTHER.hit.ref]
