from dataclasses import replace
from typing import Literal

import pytest

from ritmelli.audio.effects import StopDeck
from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.state import Download, LibraryState, Record, Tempo
from ritmelli.features.playback.state import Anchor, PlaybackState, SwapAsked, Track
from ritmelli.features.queue.state import DeckAsked
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import DownloadAudio, Downloaded, Hit
from ritmelli.storage.effects import AudioFile, SaveShelf

ID = "1234567890"
ADDED = "2000-01-01T00:00:00"
VIDEO = f"youtube:{ID}"
LINK = "https://example.com/two"
AT = Anchor(0, 30.0)
OTHERS = (
    PlaybackState(Track("mock:one", "One"), "loading", anchor=AT),
    PlaybackState(Track("mock:one", "One"), "playing", anchor=AT),
)
HIT = Hit("mock:two", "Two", 180.0, "Mock", None)
TWO = Downloaded(DownloadAudio("mock:two", "mock:two"), "two.mock", HIT, ADDED)
FILES = (AudioFile("two", "two.mock"),)
STOP = StopDeck(lane="deck.load")
RECORD = Record("two", "Two", 180.0, None, None, "Mock", ADDED, source_title="Two")
MINE = Record(
    "two",
    "Mine",
    170.0,
    None,
    "thumb",
    "Channel",
    "1999-01-01T00:00:00",
    last_position=42.0,
    plays=3,
    quick=True,
    lufs=-9.0,
    album_title="Album",
    album_artist="Artist",
    video_thumb="video",
    cover_looked_up=True,
    tempo=Tempo(120.0, None),
    short_title="M",
    played_at=ADDED,
    icon="bell",
    source_title="First",
)


@pytest.mark.parametrize(("similar", "seed"), [(False, None), (True, "One")])
def test_the_record_goes_on_the_shelf_and_the_deck_loading_its_link_keeps_it(
    similar: bool, seed: str | None
) -> None:
    fetched = f"youtube:{LINK}"
    running = Download(fetched, "download", "x", "running", 0.5, None, None, True, 0.0)
    other = replace(running, id="mock:one")
    tempo = Tempo(127.46, None)
    deck = PlaybackState(
        Track(fetched, "x", similar=similar, seed_title=seed), "loading", None, True, AT
    )
    deck = replace(deck, starting=True)
    library = LibraryState(shelf=(RECORD,), downloads=(running, other))
    start = State().put(library).put(deck)
    start = start.put(AutoplayState(analyzed=(VideoTempo(VIDEO, tempo),)))
    hit = Hit(VIDEO, "Two", 180.0, "Channel", "thumb")
    event = Downloaded(DownloadAudio(fetched, fetched), f"{ID}.webm", hit, ADDED)
    record = Record(ID, "Two", 180.0, ID, "thumb", "Channel", ADDED, tempo=tempo)
    record = replace(record, source_title="Two")
    done = replace(running, status="done", progress=1.0, record_id=ID, label="Two")
    files = (AudioFile(ID, f"{ID}.webm"),)
    track = Track(
        f"shelf:{ID}", "Two", 180.0, "Channel", "thumb", tempo, LINK, similar, seed
    )
    assert downloaded(start, event) == Outcome(
        start.put(LibraryState(shelf=(RECORD, record), downloads=(done, other))),
        effects=(SaveShelf((RECORD, record), files, ended=(fetched,)), STOP),
        events=(DeckAsked(track, 30.0, True, of=STOP),),
    )


@pytest.mark.parametrize("deck", OTHERS)
def test_a_record_on_the_shelf_stays_as_it_is_and_another_deck_too(
    deck: PlaybackState,
) -> None:
    shelf = (replace(RECORD, id="one"), MINE, replace(RECORD, id="three"))
    start = State().put(LibraryState(shelf=shelf)).put(deck)
    assert downloaded(start, TWO) == Outcome(
        start, effects=(SaveShelf(shelf, FILES, ended=("mock:two",)),)
    )


@pytest.mark.parametrize("status", ["playing", "paused"])
def test_the_deck_on_the_stream_asks_for_the_file_of_its_record(
    status: Literal["playing", "paused"],
) -> None:
    start = State().put(PlaybackState(Track("mock:two", "Two"), status))
    assert downloaded(start, TWO) == Outcome(
        start.put(LibraryState(shelf=(RECORD,))),
        effects=(SaveShelf((RECORD,), FILES, ended=("mock:two",)),),
        events=(SwapAsked("two"),),
    )
