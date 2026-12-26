from dataclasses import replace

import pytest

from ritmelli.features.autoplay.on_album_track_found_test import OTHER, TEMPO, VIDEO
from ritmelli.features.autoplay.ops.swap import swap, swapped
from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.state import LibraryState, Record, Tempo
from ritmelli.features.playback.state import Track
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
