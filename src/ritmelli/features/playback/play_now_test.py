from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.state import DownloadAsked, LibraryState, Record, Tempo
from ritmelli.features.playback.play_now import PlayNow
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.state import DeckAsked
from ritmelli.kernel import Outcome, Rejected, Result, State
from ritmelli.sources.effects import SearchTracks
from ritmelli.testing import run, sent

KEPT = Tempo(98.0, None)
MEASURED = Tempo(127.46, None)
HORN = Record(
    "r1", "Horn", 5.0, "aaaaaaaaaaa", "thumb", "Channel", "2000-01-01", tempo=KEPT
)
TWO = "youtube:bbbbbbbbbbb"
HEARD = AutoplayState(analyzed=(VideoTempo(TWO, MEASURED),))
START = State().put(LibraryState(shelf=(HORN,))).put(HEARD)
LINK = "https://example.com/two"
SHARED = "https://youtu.be/bbbbbbbbbbb"
THUMB = "https://i.ytimg.com/vi/bbbbbbbbbbb/mqdefault.jpg"


def test_no_video_or_a_bad_duration_refuses_and_any_other_text_searches_first() -> None:
    assert run(START, PlayNow()) == Outcome(
        START, rejected=Rejected("playback.nothing_to_play")
    )
    below = PlayNow(youtube_id="bbbbbbbbbbb", duration=-1.0)
    assert run(START, below) == Outcome(
        START, rejected=Rejected("playback.bad_duration")
    )
    past = PlayNow(url=LINK, duration=86400.5)
    assert run(START, past) == Outcome(START, rejected=Rejected("playback.too_long"))
    example = sent(PlayNow)
    assert run(START, example) == Outcome(START, reply_on=SearchTracks("one", 1, 0))


def test_a_video_on_the_shelf_plays_its_file_from_the_start_and_never_on_top() -> None:
    horn = Track("shelf:r1", "Horn", 5.0, "Channel", "thumb", KEPT, "aaaaaaaaaaa")
    asked: Outcome[Result] = Outcome(START, events=(DeckAsked(horn, 0.0, False),))
    assert run(START, PlayNow(youtube_id="aaaaaaaaaaa")) == asked
    assert run(START, PlayNow(url="https://youtu.be/aaaaaaaaaaa")) == asked


def test_another_plays_its_stream_and_downloads_unless_the_shelf_did_not_open() -> None:
    given = PlayNow(" bbbbbbbbbbb ", title="Two", channel="C", thumb="T", duration=0.0)
    two = Track(TWO, "Two", 0.0, "C", "T", MEASURED, "bbbbbbbbbbb")
    assert run(START, given) == Outcome(
        START, events=(DeckAsked(two, 0.0, False), DownloadAsked(TWO, "Two"))
    )
    pasted = Track(
        TWO, SHARED, None, None, THUMB, MEASURED, "bbbbbbbbbbb", from_youtube=True
    )
    played = (DeckAsked(pasted, 0.0, False), DownloadAsked(TWO, SHARED))
    assert run(START, PlayNow(url=SHARED)) == Outcome(START, events=played)
    link, http = f"youtube:{LINK}", "http://example.com/three"
    asked = DeckAsked(Track(link, LINK, video=LINK), 0.0, False)
    downloaded = (asked, DownloadAsked(link, LINK))
    assert run(START, PlayNow(url=LINK)) == Outcome(START, events=downloaded)
    blocked = START.put(LibraryState(shelf=(HORN,), unread=("library/shelf.json",)))
    alone = DeckAsked(Track(f"youtube:{http}", http, video=http), 0.0, False)
    assert run(blocked, PlayNow(url=http)) == Outcome(blocked, events=(alone,))
