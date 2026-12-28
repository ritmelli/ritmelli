from dataclasses import replace

from ritmelli.audio.effects import PositionRead, ReadPosition
from ritmelli.features.library.state import Download, LibraryState, Record, Tempo
from ritmelli.features.playback.on_position_read import position_read
from ritmelli.features.playback.play import Play, Played
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.playback.stop import Stop
from ritmelli.features.queue.state import DeckAsked
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.testing import run

R1 = Record("r1", "One", 200.0, None, "cover", "Channel", "", last_position=42.0)
DECK = Played(on_top=False)
BPM = Tempo(98.0, None)
LINK = "https://example.com/one"


def test_a_record_the_shelf_lacks_is_refused() -> None:
    start = State().put(LibraryState(shelf=(R1,)))
    refused = Rejected("playback.missing")
    assert run(start, Play("x")) == Outcome(start, rejected=refused)


def test_resume_plays_from_the_last_position_and_the_same_record_keeps_repeat() -> None:
    video = "abcdefghijk"
    shelf = LibraryState(shelf=(replace(R1, youtube_id=video),))
    streaming = PlaybackState(Track(f"youtube:{video}", "One"), repeat=True)
    start = State().put(shelf).put(streaming)
    track = Track("shelf:r1", "One", 200.0, "Channel", "cover", video=video)
    asked = DeckAsked(track, 42.0, True)
    played = run(start, Play("r1", resume=True))
    assert played == Outcome(start, events=(asked,), result=DECK)


def test_a_record_of_no_length_plays_from_0_with_repeat_and_its_link() -> None:
    record = replace(R1, duration=None, youtube_id="1234567890", tempo=BPM)
    got = Download(
        f"youtube:{LINK}", "download", "One", "done", 1.0, None, "r1", False, 0
    )
    other = replace(got, id="mock:two", record_id="r2")
    start = State().put(LibraryState(shelf=(record,), downloads=(other, got)))
    track = Track("shelf:r1", "One", None, "Channel", "cover", BPM, LINK)
    asked = DeckAsked(track, 0.0, True)
    played = run(start, Play("r1", repeat=True))
    assert played == Outcome(start, events=(asked,), result=DECK)

    stream = replace(track, ref=got.id)
    deck = start.put(PlaybackState(stream, "playing", repeat=True))
    assert run(deck, Play("r1")).events == (asked,)
    other = replace(stream, video="bbbbbbbbbbb")
    live = deck.put(PlaybackState(other, "playing", repeat=True))
    assert run(live, Play("r1")).events == (replace(asked, repeat=False),)
    assert run(live, Stop()).effects[0] == ReadPosition("save:youtube:bbbbbbbbbbb")
    stopped = run(deck, Stop())
    read = ReadPosition(f"save:{got.id}")
    assert stopped.effects[0] == read
    saved = position_read(stopped.state, PositionRead(read, 37.0)).state
    resumed = run(saved, Play("r1", resume=True))
    assert resumed.events == (DeckAsked(track, 37.0, False),)
