from dataclasses import replace

from ritmelli.features.autoplay.on_album_track_found import swap_for_album_track
from ritmelli.features.autoplay.on_album_track_found_test import ALBUM
from ritmelli.features.autoplay.on_similar_found import similar_found
from ritmelli.features.autoplay.on_similar_found_test import ASKED, similar
from ritmelli.features.autoplay.ops.next_hour import left_to_add
from ritmelli.features.autoplay.ops.refuse import refuse_with_songs
from ritmelli.features.autoplay.ops.swap_test import CLIP, SAVED
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.state import QueueState
from ritmelli.sources.effects import (
    AlbumTrack,
    AlbumTrackFound,
    FindAlbumTrack,
    Hit,
    Similar,
    SimilarFound,
)


def test_a_new_list_keeps_the_row_of_a_saved_song_of_the_queue() -> None:
    clip, song = similar("Clip0000001", "video"), similar("song0000001")
    cased = similar("clip0000001", "video")
    out = AutoplayState(refused=(cased.hit.ref,), found_of=ASKED.ref)
    listed = SAVED.put(replace(out, found=(cased, clip)))
    after = similar_found(listed, SimilarFound(ASKED, (song,))).state
    assert after[AutoplayState].found == (clip, song)


def test_a_saved_mix_entry_keeps_its_recording_and_leaves_out_its_album_track() -> None:
    hit = Hit(CLIP, "One", 200.0, "Artist - Topic", None)
    mix = SimilarFound(ASKED, (Similar(hit, None),))
    listed = similar_found(SAVED.put(QueueState()), mix)
    lookup = FindAlbumTrack(hit, None)
    assert listed.effects == (lookup,)
    album = AlbumTrack(ALBUM, "One", "Artist", None, 200.0)
    answer = AlbumTrackFound(lookup, album)
    (entry,) = listed.state[QueueState].items
    kept = swap_for_album_track(listed.state, answer).state
    assert kept[QueueState].items == (entry,)
    moved = kept.put(QueueState(items=(replace(entry, pinned=True),)))
    assert follow(moved, Track(ALBUM, "One"))[QueueState].items == ()
    removed = refuse_with_songs(listed.state.put(QueueState()), (entry,))
    late = swap_for_album_track(removed, answer).state
    song = Similar(replace(hit, ref=ALBUM, channel="Artist"), "song")
    other = similar("other000001")
    seed = Track("youtube:seed0000002", "Next")
    radio = SimilarFound(replace(ASKED, ref=seed.ref), (song, other))
    after = similar_found(follow(late, seed), radio).state
    assert [each.ref for each in after[QueueState].items] == [other.hit.ref]
    third = Similar(replace(song.hit, ref="youtube:third000001"), "song")
    copy = Similar(replace(hit, ref="youtube:copy0000001"), None)
    rows = (*mix.tracks, replace(third, kind=None), copy)
    listed_again = replace(radio, tracks=rows)
    once = similar_found(follow(kept, seed), listed_again).state
    assert [each.ref for each in once[QueueState].items] == [CLIP]
    assert left_to_add(once) == []
    offered = similar_found(follow(kept, seed), replace(radio, tracks=(third,))).state
    (gone,) = offered[QueueState].items
    refused = refuse_with_songs(offered.put(QueueState()), (gone,))
    last = Track("youtube:seed0000003", "Last")
    remaining = (*mix.tracks, replace(other, kind=None))
    again = SimilarFound(replace(ASKED, ref=last.ref), remaining)
    refilled = similar_found(follow(refused, last), again).state
    assert [each.ref for each in refilled[QueueState].items] == [other.hit.ref]
