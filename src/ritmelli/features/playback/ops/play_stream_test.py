from dataclasses import replace

import pytest

from ritmelli.audio.effects import LoadDeck
from ritmelli.features.library.state import LibraryState, Record, VideoLoudness
from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.play_now import PlayNow
from ritmelli.features.playback.play_now_test import KEPT as BPM
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.track_video_test import GOT, LINK, LINKED
from ritmelli.features.queue.state import DeckAsked
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.storage.effects import AudioFound, FindAudio

RESOLVED = Resolved(Resolve("mock:one", lane="deck.load"), "memory:mock:one")
ONE = Record(
    "r1", "One", 200.0, "dQw4w9WgXcQ", None, None, "2000-01-01T00:00:00", lufs=-9.5
)
KEPT = (VideoLoudness("youtube:zyxwvutsrqp", -7.1),)
FILE = AudioFound(FindAudio("r1"), "library/one.webm")
STREAM = Resolved(Resolve("youtube:zyxwvutsrqp", lane="deck.load"), "https://e.com/2")


def load_link(video: str | None) -> tuple[State, LoadDeck]:
    saved = replace(LINKED, tempo=BPM, lufs=-8.5)
    old = State().put(LibraryState((saved,), (GOT,)))
    ask = PlayNow(url=LINK).apply(old).events[0]
    assert isinstance(ask, DeckAsked) and ask.track.tempo is None
    deck = PlaybackState(ask.track, "loading", anchor=Anchor(0, 0), starting=True)
    ready = play_stream(old.put(deck), Resolved(Resolve(GOT.id), "stream", video))
    assert isinstance(ready.reply_on, LoadDeck)
    return ready.state, ready.reply_on


def test_play_stream_loads_from_the_anchor_with_repeat_in_the_deck_lane() -> None:
    one = Track("mock:one", "One")
    deck = PlaybackState(one, "loading", repeat=True, anchor=Anchor(0, 30.0))
    state = State().put(deck)
    load_deck = LoadDeck("memory:mock:one", 30.0, True, None, lane="deck.load")
    told = state.put(replace(deck, load_sent=True))
    assert play_stream(state, RESOLVED) == Outcome(told, reply_on=load_deck)


def test_a_deck_with_no_anchor_loads_the_stream_from_second_0() -> None:
    loading = PlaybackState(Track("mock:one", "One"), "loading")
    state = State().put(loading)
    deck = LoadDeck("memory:mock:one", 0.0, False, None, lane="deck.load")
    told = state.put(replace(loading, load_sent=True))
    assert play_stream(state, RESOLVED) == Outcome(told, reply_on=deck)


def test_play_stream_cuts_the_anchor_against_the_duration_the_stream_gives() -> None:
    loading = PlaybackState(
        Track("mock:one", "One"), "loading", anchor=Anchor(0, 150.0)
    )
    found = Resolved(
        Resolve("mock:one", lane="deck.load"), "memory:mock:one", duration=100.0
    )
    told = PlaybackState(
        Track("mock:one", "One", 100.0),
        "loading",
        anchor=Anchor(0, 99.95),
        load_sent=True,
    )
    load_deck = LoadDeck("memory:mock:one", 99.95, False, None, lane="deck.load")
    assert play_stream(State().put(loading), found) == Outcome(
        State().put(told), reply_on=load_deck
    )


@pytest.mark.parametrize(
    ("track", "found", "lufs", "tag"),
    [
        (Track("shelf:r1", "One"), FILE, -9.5, "youtube:dQw4w9WgXcQ"),
        (Track("youtube:zyxwvutsrqp", "Other", channel="Vale"), STREAM, -7.1, None),
        (None, RESOLVED, None, None),
    ],
)
def test_the_deck_loads_with_the_loudness_of_its_record_or_of_its_video(
    track: Track | None,
    found: Resolved | AudioFound,
    lufs: float | None,
    tag: str | None,
) -> None:
    library = LibraryState(shelf=(ONE,), loudness=KEPT)
    loading = PlaybackState(track, "loading")
    state = State().put(library).put(loading)
    told = state.put(replace(loading, load_sent=track is not None))
    load_deck = LoadDeck(found.stream, 0.0, False, lufs, tag, lane="deck.load")
    assert play_stream(state, found) == Outcome(told, reply_on=load_deck)
