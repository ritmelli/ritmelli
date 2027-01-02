from dataclasses import replace

from ritmelli.features.autoplay.ops.next_hour import left_to_add
from ritmelli.features.autoplay.ops.refuse import refuse, refuse_with_songs
from ritmelli.features.autoplay.ops.songs import leave_out_songs
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, Track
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


def test_the_album_track_known_of_a_clip_held_played_or_refused_stays_out() -> None:
    clip, album, start = "youtube:aBcD234-x_Y", "youtube:eFgH567-z_W", State()
    played = ("youtube:bbbbbbbbbbb", clip, "youtube:AAAAAAAAAAA")
    second, other = "youtube:AAAAAAAAAAA", "youtube:ccccccccccc"
    refs = (album, other, album.lower(), "youtube:eFgH567-z_V")
    found = tuple(
        Similar(Hit(ref, f"Song {n}", 200.0, None, None), "song")
        for n, ref in enumerate(refs)
    )
    track = AlbumTrack(album, "Song", "2", None, None)
    rows = (
        VideoAlbumTrack("youtube:bbbbbbbbbbb", None),
        VideoAlbumTrack(clip.lower(), replace(track, ref=album.lower())),
        VideoAlbumTrack(clip, track),
        VideoAlbumTrack(second, replace(track, ref=other)),
    )
    listed = AutoplayState(found=found, looked_up=rows)
    chosen = (Entry("q1", clip, "Clip"), Entry("q2", second, "Clip"))
    moved = tuple(replace(each, similar=True, pinned=True) for each in chosen)
    playing = PlaybackState(Track(clip, "Clip"), "playing")
    record = Record("r1", "Clip", None, clip[8:], None, None, "")
    shelf = start.put(LibraryState(shelf=(record,))).put(listed)
    saved, deleted = replace(moved[0], ref="shelf:r1"), f"shelf:{second[8:]}"
    for state in (
        start.put(listed).put(QueueState(items=moved)),
        start.put(listed).put(QueueState(items=chosen)),
        start.put(listed).put(playing).put(QueueState(items=moved[1:])),
        start.put(listed).put(QueueState(played=played)),
        start.put(replace(listed, refused=(clip, second))),
        refuse(shelf, (saved, replace(moved[1], ref=deleted))),
    ):
        assert [each.ref for each in left_to_add(state)] == [*refs[2:]]
    assert [each.ref for each in left_to_add(start.put(listed))] == [*refs]
    link = Track("youtube:link", "Clip", video=clip[8:])
    for state, left in (
        (refuse_with_songs(shelf, (saved,)), [other]),
        (refuse_with_songs(shelf, (replace(moved[1], ref=deleted),)), [album]),
        (leave_out_songs(shelf, (link,)), [album, other]),
    ):
        assert [each.ref for each in left_to_add(state)] == [*left, refs[3]]


def test_the_title_of_the_album_track_of_a_queued_song_stays_out() -> None:
    queued = Entry("q1", "youtube:queued00001", "Clip", similar=True, kind="song")
    album = AlbumTrack("youtube:album000001", "Open Door", "Artist", None, None)
    live = replace(CAND.hit, title="Open Door (Live)", channel="Some Records")
    known = (VideoAlbumTrack(queued.ref, album),)
    listed = AutoplayState(found=(Similar(live, "song"),), looked_up=known)
    assert not left_to_add(State().put(listed).put(QueueState((queued,))))
