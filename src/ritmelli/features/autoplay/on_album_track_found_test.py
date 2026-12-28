from dataclasses import replace

import pytest

from ritmelli.features.autoplay.on_album_track_found import swap_for_album_track
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack, VideoTempo
from ritmelli.features.library.state import Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import (
    AlbumTrack,
    AlbumTrackFound,
    FindAlbumTrack,
    Hit,
    Resolve,
)
from ritmelli.storage.effects import SaveAlbumTracks

CLIP = "youtube:clip0000001"
TITLE = "Artist - Song (Official Video)"
THUMB = "https://i.ytimg.com/vi/clip0000001/mqdefault.jpg"
COVER = "https://lh3.googleusercontent.com/album=w544-h544"
ALBUM = "youtube:album000001"
CHOSEN = Entry("q1", CLIP, TITLE, 275.0, "ArtistVEVO", THUMB)
OTHER = Entry("q2", "youtube:other000001", "Other", 200.0, "Channel", similar=True)
TEMPO = Tempo(120.0, None)
VIDEO = replace(CHOSEN, qid="q3", similar=True, kind="video", tempo=TEMPO)
LAST = Entry("q4", "youtube:last0000001", "Last", 200.0, "Channel", similar=True)
QUEUE = QueueState(items=(CHOSEN, OTHER, VIDEO, LAST), next_qid=5)
ASKED = FindAlbumTrack(Hit(CLIP, TITLE, 275.0, "ArtistVEVO", THUMB), "video")
PLAYED = State().put(replace(QUEUE, played=(ALBUM,)))
GONE = State().put(replace(QUEUE, items=(CHOSEN, OTHER, LAST)))
EARLIER = VideoAlbumTrack("youtube:earlier0001", None)


def found(cover: str | None, /) -> AlbumTrackFound:
    return AlbumTrackFound(ASKED, AlbumTrack(ALBUM, "Song", "Artist", cover, 238.0))


@pytest.mark.parametrize(("cover", "thumb"), [(COVER, COVER), (None, THUMB)])
def test_the_album_track_takes_the_place_of_the_similar_video_which_then_stays_out(
    cover: str | None, thumb: str
) -> None:
    tempo = Tempo(98.0, None)
    measured = AutoplayState(analyzed=(VideoTempo(ALBUM, tempo),))
    start = State().put(QUEUE).put(replace(measured, looked_up=(EARLIER,)))
    album = Entry(
        "q3", ALBUM, "Song", 238.0, "Artist", thumb, similar=True, kind="song"
    )
    swapped = replace(QUEUE, items=(CHOSEN, OTHER, replace(album, tempo=tempo), LAST))
    looked_up = (EARLIER, VideoAlbumTrack(CLIP, found(cover).track))
    autoplay = replace(measured, looked_up=looked_up)
    after = start.put(swapped).put(autoplay)
    saved = SaveAlbumTracks(looked_up)
    assert swap_for_album_track(start, found(cover)) == Outcome(after, effects=(saved,))


@pytest.mark.parametrize(
    ("start", "event"),
    [
        (State().put(QUEUE), AlbumTrackFound(ASKED, None)),
        (PLAYED, found(COVER)),
        (GONE, found(COVER)),
    ],
)
def test_no_album_track_one_that_played_or_an_entry_gone_leaves_the_queue_and_is_kept(
    start: State, event: AlbumTrackFound
) -> None:
    looked_up = (VideoAlbumTrack(CLIP, event.track),)
    after = start.put(AutoplayState(looked_up=looked_up))
    saved = SaveAlbumTracks(looked_up)
    assert swap_for_album_track(start, event) == Outcome(after, effects=(saved,))


def test_the_first_album_track_tells_the_transition_and_is_measured() -> None:
    deck = PlaybackState(Track("mock:deck", "Deck"), "playing")
    start = State().put(deck).put(QueueState(items=(VIDEO, OTHER)))
    start = start.put(AutoplayState(settled=True))
    album = Entry(
        "q3", ALBUM, "Song", 238.0, "Artist", COVER, similar=True, kind="song"
    )
    looked_up = (VideoAlbumTrack(CLIP, found(COVER).track),)
    after = start.put(QueueState(items=(album, OTHER))).put(
        AutoplayState(
            analyzing=ALBUM,
            analyzing_duration=238.0,
            looked_up=looked_up,
            settled=True,
        )
    )
    events = (NextChanged(swapped=True),)
    effects = (SaveAlbumTracks(looked_up), Resolve(ALBUM, lane="autoplay.tempo"))
    assert swap_for_album_track(start, found(COVER)) == Outcome(after, effects, events)
    topic = Track("youtube:aaaaaaaaaaa", "Song Title", channel="Artist - Topic")
    now = start.put(replace(deck, track=topic))
    track = AlbumTrack(ALBUM, topic.title, "Artist", COVER, 238.0)
    late = swap_for_album_track(now, AlbumTrackFound(ASKED, track))
    assert late.state[QueueState].items == (OTHER,)
    assert late.events == events
