from ritmelli.features.request.on_tracks_found import Requested
from ritmelli.features.request.request import HITS, Request
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.sources.effects import FindSongs, SearchTracks
from ritmelli.testing import run

SHORT = "https://youtu.be/abcdefghijk"
WATCH = "https://www.youtube.com/watch?v=abcdefghijk"
MOBILE = "http://m.youtube.com/watch?v=abcdefghijk"
MUSIC = "https://music.youtube.com/watch?v=abcdefghijk"
GOOGLE = "https://youtube.googleapis.com/v/abcdefghijk"
PLAYLIST = "https://www.youtube.com/playlist?list=x"
LOOKALIKE = "https://youtube.com.example.com/?v=abcdefghijk"


def waits(search: FindSongs | SearchTracks) -> Outcome[Requested]:
    return Outcome(State(), reply_on=search)


def test_a_link_searches_its_own_video_and_any_other_trimmed_text_songs() -> None:
    songs = FindSongs("one", 3, tag="queue")
    assert run(State(), Request(" one ", "queue")) == waits(songs)
    video = SearchTracks(SHORT, 1, 0, tag="queue")
    assert run(State(), Request(f" {SHORT} ", "queue")) == waits(video)
    named = FindSongs(f"one {WATCH}", int(HITS), tag="now")
    assert run(State(), Request(f"one {WATCH}")) == waits(named)
    playlist = FindSongs(PLAYLIST, int(HITS), tag="now")
    assert run(State(), Request(PLAYLIST)) == waits(playlist)
    lookalike = FindSongs(LOOKALIKE, int(HITS), tag="now")
    assert run(State(), Request(LOOKALIKE)) == waits(lookalike)


def test_a_text_of_only_spaces_is_refused() -> None:
    refused = Rejected("request.empty")
    assert run(State(), Request("  ")) == Outcome(State(), rejected=refused)


def test_another_searches_eight_over_exact_title_five_and_a_link_only_one() -> None:
    both = Request("one", another=True, exact_title=True)
    assert run(State(), both) == waits(FindSongs("one", 8, tag="now another"))
    only_exact = Request("one", "queue", exact_title=True)
    exact = FindSongs("one", 5, tag="queue exact")
    assert run(State(), only_exact) == waits(exact)
    video = waits(SearchTracks(SHORT, 1, 0, tag="now"))
    assert run(State(), Request(WATCH, another=True)) == video
    assert run(State(), Request(MOBILE, exact_title=True)) == video
    assert run(State(), Request(MUSIC)) == run(State(), Request(GOOGLE)) == video
    player = "https://www.youtube.com/embed/videoseries?list=x&v=zyxwvutsrqp"
    assert run(State(), Request(f"{player} {SHORT}")) == video
