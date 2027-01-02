from dataclasses import replace

import pytest

from ritmelli.features.autoplay.on_album_track_found_test import OTHER, TEMPO, VIDEO
from ritmelli.features.autoplay.ops.swap import swap, swapped
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack, VideoTempo
from ritmelli.features.library.state import LibraryState, Record, Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.renamed import renamed
from ritmelli.features.queue.ops.renamed_test import EDITED
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack

TRACK = AlbumTrack("youtube:Album", " a SONG ", " the BAND ", " Cover.jpg ", 238.6)
BARE = replace(TRACK, artist=None, duration=None)
MEASURED = AutoplayState(analyzed=(VideoTempo(TRACK.ref, Tempo(98.0, None)),))
OF_CLIP = replace(EDITED, youtube_id="Clip0000001", tempo=TEMPO)
RENAMED = replace(OF_CLIP, album_title=OF_CLIP.title)
OWN = replace(EDITED, id="r2", title="Own", youtube_id="Album")
FOUND = replace(VIDEO, ref="youtube:Clip0000001", thumb=" Clip.jpg ")
CAME_BACK = replace(FOUND, kind=None, video="Clip0000001")
HEAD = replace(CAME_BACK, qid="q2", ref="shelf:r1", title="One", channel="Artist")
SAVED = State().put(QueueState((HEAD,))).put(LibraryState(shelf=(OF_CLIP,)))
PINNED = replace(CAME_BACK, kind="video", pinned=True, seed_title="Seed")
NAMED = replace(OTHER, album_title="Two, live", album_artist="Duo", video="Clip0000001")
NEAR = (
    replace(NAMED, ref="youtube:CLIP0000001"),
    replace(NAMED, ref="youtube:Clip0000002"),
    replace(NAMED, ref=FOUND.ref, similar=False),
)
PAST = QueueState(
    history=(Track("mock:past", "Past"),), played=("youtube:ALBUM", "youtube:Album2")
)


@pytest.mark.parametrize(
    ("clip", "shelf", "track", "thumb"),
    [
        (FOUND, (RENAMED,), TRACK, " Cover.jpg "),
        (CAME_BACK, (OF_CLIP, OWN), BARE, " Cover.jpg "),
        (PINNED, (RENAMED, OWN), replace(TRACK, cover=None), " Clip.jpg "),
    ],
)
def test_the_album_track_takes_the_place_of_the_clip_and_no_name_of_its_record(
    clip: Entry, shelf: tuple[Record, ...], track: AlbumTrack, thumb: str
) -> None:
    queue = replace(PAST, items=(*NEAR, clip, replace(clip, qid="q9")))
    held = State().put(LibraryState(shelf=shelf)).put(MEASURED).put(queue)
    start = renamed(held, shelf[0])
    *near, named, again = start[QueueState].items
    placed = replace(
        clip,
        ref="youtube:Album",
        title=" a SONG ",
        duration=track.duration,
        channel=track.artist,
        thumb=thumb,
        kind="song",
        tempo=Tempo(98.0, None),
        video=None,
    )
    after = start.put(replace(PAST, items=(*near, placed, again)))
    assert swap(start, clip.ref, track) == after
    assert swap(after, NEAR[1].ref, track) == after
    assert swap(start, clip.ref, None) == start
    assert swapped(start, named, None) == named


def test_the_fifth_similar_song_after_twenty_chosen_becomes_its_album_track() -> None:
    clip = replace(FOUND, seed_title="Seed", album_title="Mine", album_artist="Singer")
    before = tuple(
        replace(OTHER, qid=f"o{n}", ref=f"youtube:before{n:05}", similar=n >= 20)
        for n in range(24)
    )
    album = Entry("q3", "youtube:Album", " a SONG ", 238.6, " the BAND ", " Cover.jpg ")
    placed = replace(album, similar=True, seed_title="Seed", kind="song")
    start, after = (State().put(QueueState(items=(*before, e))) for e in (clip, placed))
    assert swap(start, clip.ref, TRACK) == after


def test_a_clip_leaves_when_its_album_track_is_the_song_the_deck_still_loads() -> None:
    song = replace(TRACK, title="Song Title")
    looked_up = AutoplayState(looked_up=(VideoAlbumTrack(FOUND.ref, song),))
    deck = PlaybackState(Track("mock:deck", "Song Title"), "loading")
    start = State().put(looked_up).put(deck)
    queue = start.put(QueueState(items=(FOUND, OTHER)))
    assert swap(queue, FOUND.ref, song) == start.put(QueueState(items=(OTHER,)))


def test_the_clip_on_the_deck_leaves_out_the_names_of_each_album_track() -> None:
    later = replace(TRACK, ref="youtube:Later", title="Song Title")
    known = AutoplayState(looked_up=(VideoAlbumTrack(TRACK.ref, later),))
    deck = State().put(PlaybackState(Track(FOUND.ref, "Clip"), "playing")).put(known)
    heard = swap(deck, FOUND.ref, TRACK)[AutoplayState].left_out_songs
    assert {"a song", "song title"} <= {*heard}
