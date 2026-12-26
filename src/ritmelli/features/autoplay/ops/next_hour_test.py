from dataclasses import replace

from ritmelli.features.autoplay.ops.next_hour import left_to_add
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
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
    track = AlbumTrack(album, "Song", None, None, None)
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
    for state in (
        start.put(listed).put(QueueState(items=moved)),
        start.put(listed).put(QueueState(items=chosen)),
        start.put(listed).put(playing).put(QueueState(items=moved[1:])),
        start.put(listed).put(QueueState(played=played)),
        start.put(replace(listed, refused=(clip, second))),
    ):
        assert [each.ref for each in left_to_add(state)] == [*refs[2:]]
    assert [each.ref for each in left_to_add(start.put(listed))] == [*refs]
