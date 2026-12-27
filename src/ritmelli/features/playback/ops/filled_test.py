from dataclasses import replace

import pytest

from ritmelli.features.playback.ops.filled import filled
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.state import Entry
from ritmelli.sources.effects import Resolve, Resolved

SOUNDCLOUD = "https://soundcloud.com/artist/track"
LIVE = "https://www.youtube.com/live/abcdefghijk?si=x"
THUMB = "https://i.ytimg.com/vi/abcdefghijk/mqdefault.jpg"
PASTED = [
    (Track("youtube:abcdefghijk", "https://youtu.be/abcdefghijk"), "Moons", "Moons"),
    (Track(f"youtube:{SOUNDCLOUD}", SOUNDCLOUD), None, SOUNDCLOUD),
]


def stream(track: Track, title: str | None) -> Resolved:
    return Resolved(Resolve(track.ref), "e.com/1", None, 213.0, title, "Vale", THUMB)


@pytest.mark.parametrize(("track", "title", "shown"), PASTED)
def test_a_pasted_link_takes_the_title_channel_length_and_cover_of_its_stream(
    track: Track, title: str | None, shown: str
) -> None:
    told = Track(track.ref, shown, 213.0, "Vale", THUMB)
    assert filled(track, stream(track, title)) == told


def test_a_track_keeps_the_title_channel_length_and_cover_it_has() -> None:
    track = Track("youtube:abcdefghijk", "Two", 200.0, "Kept", "https://e.com/2.jpg")
    assert filled(track, stream(track, "Moons")) == track


def test_a_ref_that_names_no_video_takes_the_youtube_video_of_its_stream() -> None:
    live = Track(f"youtube:{LIVE}", LIVE, video=LIVE)
    other = Track(f"youtube:{SOUNDCLOUD}", SOUNDCLOUD, video=SOUNDCLOUD)
    queued = Entry("q1", "youtube:abcdefghijk", "One")
    found = Resolved(Resolve(live.ref), "e.com/1", "abcdefghijk")
    assert filled(live, found).video == "abcdefghijk"
    assert filled(other, replace(found, id="1234567890")).video == SOUNDCLOUD
    assert filled(queued, found).video is None


def test_a_bare_id_is_sure_once_the_answer_to_it_has_the_same_id() -> None:
    bare = Track("youtube:abcdefghijk", "Two", video="abcdefghijk")
    link = Track("youtube:https://e.com/abcdefghijk", "Two", video="abcdefghijk")
    answers = (
        (bare, "abcdefghijk", True),
        (bare, "zyxwvutsrqp", False),
        (link, "abcdefghijk", False),
        (replace(bare, video=None), "abcdefghijk", False),
        (replace(bare, video=SOUNDCLOUD), "abcdefghijk", False),
        (replace(bare, from_youtube=True), None, True),
    )
    assert [
        filled(track, Resolved(Resolve(track.ref), "e.com/1", video)).from_youtube
        for track, video, _ in answers
    ] == [told for *_, told in answers]
