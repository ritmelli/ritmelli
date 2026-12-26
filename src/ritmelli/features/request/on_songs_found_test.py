from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.request.on_songs_found import songs_found
from ritmelli.features.request.on_tracks_found import Requested
from ritmelli.features.request.on_tracks_found_test import plays
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import FindSongs, Hit, SearchTracks, SongsFound

SONG = Hit("youtube:song1234567", "Calm", 200.0, "Artist", "mock:art")
ON_DECK = Hit("youtube:ondeck12345", "Band - Wave", 210.0, None, None)
LIVE = Hit("youtube:wavelive123", "Wave (Live)", 220.0, None, None)
PLAYING = State().put(PlaybackState(Track(ON_DECK.ref, ON_DECK.title), "playing"))


def sung(start: State, hits: tuple[Hit, ...], tag: str) -> Outcome[Requested]:
    return songs_found(start, SongsFound(FindSongs("wave", 3, tag=tag), hits))


def test_no_song_found_searches_videos_with_the_same_text_count_and_tag() -> None:
    none = SongsFound(FindSongs("wave", 8, tag="queue another"), ())
    searched = SearchTracks("wave", 8, 0, tag="queue another")
    assert songs_found(State(), none) == Outcome(State(), reply_on=searched)


def test_another_and_exact_title_choose_among_the_songs_found() -> None:
    assert sung(PLAYING, (ON_DECK, LIVE, SONG), "now another") == plays(SONG, PLAYING)
    none = Outcome(PLAYING, result=Requested("no_other_found", None, None))
    assert sung(PLAYING, (ON_DECK, LIVE), "queue another") == none
    assert sung(State(), (LIVE, SONG), "now exact") == plays(SONG)
