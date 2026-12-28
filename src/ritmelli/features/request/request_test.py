from ritmelli.features.queue.ops.keep_trying_history_test import full_history, recover
from ritmelli.features.request.on_songs_found import songs_found
from ritmelli.features.request.on_tracks_found import Requested
from ritmelli.features.request.on_tracks_found_test import NEW
from ritmelli.features.request.request import HITS, Request
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.sources.effects import FindSongs, Hit, SearchTracks, SongsFound
from ritmelli.testing import run

SHORT = "https://youtu.be/abcdefghijk"
WATCH = "https://www.youtube.com/watch?v=abcdefghijk"
MOBILE = "http://m.youtube.com/watch?v=abcdefghijk"
MUSIC = "https://music.youtube.com/watch?v=abcdefghijk"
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
    def queued_another(state: State, *hits: Hit) -> Requested | None:
        search = run(state, Request("one", "queue", another=True)).reply_on
        assert isinstance(search, FindSongs)
        return songs_found(state, SongsFound(search, hits)).result

    both = Request("one", another=True, exact_title=True)
    assert run(State(), both) == waits(FindSongs("one", 8, tag="now another"))
    only_exact = Request("one", "queue", exact_title=True)
    exact = FindSongs("one", 5, tag="queue exact")
    assert run(State(), only_exact) == waits(exact)
    other = SearchTracks(WATCH, 1, 0, tag="now")
    assert run(State(), Request(WATCH, another=True)) == waits(other)
    titled = SearchTracks(MOBILE, 1, 0, tag="now")
    assert run(State(), Request(MOBILE, exact_title=True)) == waits(titled)
    assert run(State(), Request(MUSIC)) == waits(SearchTracks(MUSIC, 1, 0, tag="now"))
    before, tried = full_history()
    oldest = Hit(before.played[0], "Oldest", None, None, None)
    assert queued_another(tried, oldest) == Requested("queued", oldest.title, 2)
    back = recover(tried)
    assert queued_another(back, oldest, NEW) == Requested("queued", NEW.title, 1)
