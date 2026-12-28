from dataclasses import replace

from ritmelli.features.autoplay.on_album_track_found import swap_for_album_track
from ritmelli.features.autoplay.on_album_track_found_test import ALBUM
from ritmelli.features.autoplay.on_similar_found import similar_found
from ritmelli.features.autoplay.on_similar_found_test import ASKED, similar
from ritmelli.features.autoplay.ops.ask_tempo_test import CHOSEN
from ritmelli.features.autoplay.ops.next_hour import left_to_add
from ritmelli.features.autoplay.ops.refuse import refuse_with_songs
from ritmelli.features.autoplay.ops.swap_test import CLIP, SAVED
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State
from ritmelli.sources import effects
from ritmelli.sources.effects import AlbumTrackFound, FindAlbumTrack, Similar

MIX = Similar(effects.Hit(CLIP, "One", 200.0, "Artist Official Channel", None), None)
LOOKUP = FindAlbumTrack(MIX.hit, None)
TRACK = effects.AlbumTrack(ALBUM, "One", "Artist", None, 200.0)
GUEST = replace(TRACK, ref="youtube:album000002", artist="Artist, Guest")
ANSWER = AlbumTrackFound(LOOKUP, TRACK)
SONG = Similar(replace(MIX.hit, ref=ALBUM, channel="Artist"), "song")
THIRD = Similar(replace(SONG.hit, ref="youtube:third000001"), "song")
OTHER = similar("other000001")
EMPTY = SAVED.put(QueueState())


def radio(state: State, number: int, *rows: Similar) -> State:
    seed = Track(f"youtube:seed{number:07d}", "Next")
    found = effects.SimilarFound(replace(ASKED, ref=seed.ref), rows)
    return similar_found(follow(state, seed), found).state


def test_a_new_list_keeps_the_row_of_a_saved_song_of_the_queue() -> None:
    cased = similar("clip0000001", "video")
    out = AutoplayState(refused=(cased.hit.ref,), found=(cased, MIX))
    after = similar_found(SAVED.put(out), effects.SimilarFound(ASKED, (OTHER,))).state
    assert after[AutoplayState].found == (MIX, OTHER)


def test_a_saved_mix_entry_keeps_its_recording_and_leaves_out_its_album_track() -> None:
    listed = similar_found(EMPTY, effects.SimilarFound(ASKED, (MIX,)))
    assert listed.effects == (LOOKUP,)
    (entry,) = listed.state[QueueState].items
    kept = swap_for_album_track(listed.state, ANSWER).state
    assert kept[QueueState].items == (entry,)
    moved = kept.put(QueueState(items=(replace(entry, pinned=True),)))
    assert follow(moved, Track(ALBUM, "One"))[QueueState].items == ()
    both = radio(moved, 2, THIRD, OTHER)
    pin, clean = both[QueueState].items
    assert (pin.ref, clean.ref) == (CLIP, OTHER.hit.ref)
    assert not left_to_add(refuse_with_songs(both.put(QueueState((clean,))), (pin,)))
    copy = Similar(replace(MIX.hit, ref="youtube:copy0000001"), None)
    once = radio(kept, 2, MIX, replace(THIRD, kind=None), copy)
    assert [each.ref for each in once[QueueState].items] == [CLIP]
    assert left_to_add(once) == []
    offered = radio(kept, 2, THIRD)
    refused = refuse_with_songs(offered.put(QueueState()), offered[QueueState].items)
    assert radio(refused, 3, MIX, OTHER)[QueueState].items[0].ref == OTHER.hit.ref


def test_a_saved_mix_entry_also_matches_the_album_lookup_of_its_album_track() -> None:
    previous = Similar(replace(SONG.hit, channel="Artist - Topic"), None)
    answer = AlbumTrackFound(FindAlbumTrack(previous.hit, None), GUEST)
    first = swap_for_album_track(radio(EMPTY, 1, previous), answer).state
    fresh = swap_for_album_track(radio(first, 2, MIX, OTHER), ANSWER).state
    upload = Similar(replace(THIRD.hit, channel=GUEST.artist), "song")
    for state in (fresh, radio(fresh, 3, MIX, OTHER)):
        entry, other = state[QueueState].items
        assert entry.ref == CLIP
        moved = state.put(QueueState((other, replace(entry, pinned=True))))
        assert follow(moved, Track(GUEST.ref, "One"))[QueueState].items == ()
        for kept, gone in (((other,), (entry,)), ((), (entry, other))):
            left = refuse_with_songs(state.put(QueueState(kept)), gone)
            assert radio(left, 4, upload)[QueueState].items == ()


def test_a_removed_mix_entry_excludes_an_upload_in_either_reply_order() -> None:
    cached = AutoplayState(looked_up=(VideoAlbumTrack(ALBUM, GUEST),))
    pending = radio(EMPTY.put(cached), 1, MIX)
    removed = refuse_with_songs(pending.put(QueueState()), pending[QueueState].items)
    upload = replace(THIRD.hit, channel="Artist - Topic")
    match = replace(ANSWER, of=FindAlbumTrack(upload, None))
    queue = QueueState((CHOSEN,), shuffle=True, built_order=("q1",), next_qid=2)
    more = tuple(similar(f"other{n:06d}") for n in range(5))
    second = radio(removed.put(queue), 2, Similar(upload, None), *more)
    candidate = second[QueueState].items[1]
    assert candidate.ref == upload.ref
    guest = replace(ANSWER, track=GUEST)
    orders = ((ANSWER, match), (match, ANSWER), (guest, match), (match, guest))
    for first, last in orders:
        start = swap_for_album_track(second, first).state
        left = swap_for_album_track(start, last).state[QueueState]
        assert [e.ref for e in left.items] == [CHOSEN.ref, *(r.hit.ref for r in more)]
        assert left.items[1:-1] == second[QueueState].items[2:]
        assert left.built_order == tuple(e.qid for e in left.items)
    pinned = second.put(QueueState((replace(candidate, pinned=True),)))
    late = swap_for_album_track(pinned, ANSWER).state
    assert swap_for_album_track(late, match).state[QueueState].items[0].pinned
