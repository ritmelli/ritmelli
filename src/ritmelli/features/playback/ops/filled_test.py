from dataclasses import replace

import pytest

from ritmelli.features.library.state import Download, LibraryState
from ritmelli.features.playback.ops.filled import filled
from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State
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
    assert filled(State(), track, stream(track, title)) == told


def test_a_track_keeps_the_title_channel_length_and_cover_it_has() -> None:
    track = Track("youtube:abcdefghijk", "Two", 200.0, "Kept", "https://e.com/2.jpg")
    assert filled(State(), track, stream(track, "Moons")) == track


def test_a_ref_that_names_no_video_takes_the_youtube_video_of_its_stream() -> None:
    live = Track(f"youtube:{LIVE}", LIVE, video=LIVE)
    other = Track(f"youtube:{SOUNDCLOUD}", SOUNDCLOUD, video=SOUNDCLOUD)
    queued = Entry("q1", "youtube:abcdefghijk", "One")
    found = Resolved(Resolve(live.ref), "e.com/1", "abcdefghijk")
    assert filled(State(), live, found).video == "abcdefghijk"
    assert filled(State(), other, replace(found, id="1234567890")).video == SOUNDCLOUD
    assert filled(State(), queued, found).video is None


def test_a_bare_id_on_the_deck_is_sure_once_answered_and_a_sure_one_stays_so() -> None:
    bare = Track("youtube:abcdefghijk", "Two")
    job = Download(bare.ref, "download", "", "running", 0.0, None, None, False, 0.0)
    asked = State().put(LibraryState(downloads=(job,)))
    sure = replace(bare, from_youtube=True)
    answer = Resolved(Resolve(bare.ref), "e.com/1", "abcdefghijk")
    cases = ((asked, bare), (State(), sure), (State(), bare))
    decks = [state.put(PlaybackState(each, "loading")) for state, each in cases]
    told = [play_stream(deck, answer).state[PlaybackState].track for deck in decks]
    assert told == [sure, sure, bare]
