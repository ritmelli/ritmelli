from dataclasses import replace
from typing import Literal

import pytest

from ritmelli.audio.effects import SwapStream
from ritmelli.features.library.state import Download, LibraryState, Record, Tempo
from ritmelli.features.playback.on_audio_found import audio_found
from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.ops.started import started
from ritmelli.features.playback.play_now import PlayNow
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.track_video_test import GOT, LINK, LINKED
from ritmelli.features.queue.state import DeckAsked
from ritmelli.features.transition.state import DeckChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.storage.effects import AudioFound, FindAudio

ONE = Record("one", "One", 180.0, None, None, "Mock", "2000-01-01T00:00:00")
BPM = Tempo(98.0, None)
TWO = Record(
    "two", "Two", 180.0, None, "thumb", "Mock", "2000-01-01T00:00:00", tempo=BPM
)
DOWNLOADS = tuple(
    Download(f"mock:{each}", "download", each, "done", 1.0, None, each, True, 0.0)
    for each in ("one", "two")
)
STREAM = Track("mock:two", "two")
AT = Anchor(7, 42.0)
FOUND = AudioFound(FindAudio("two", lane="playback.swap"), "memory:shelf:two")


def _start(deck: PlaybackState, /) -> State:
    library = LibraryState((ONE, TWO), DOWNLOADS, listen_ref="mock:two")
    return State().put(library).put(deck)


@pytest.mark.parametrize(
    ("status", "similar", "seed"), [("playing", False, None), ("loading", True, "One")]
)
def test_the_deck_on_the_stream_goes_on_from_the_file_with_its_anchor(
    status: Literal["playing", "loading"], similar: bool, seed: str | None
) -> None:
    stream = replace(STREAM, similar=similar, seed_title=seed)
    start = _start(PlaybackState(stream, status, anchor=AT))
    track = Track(
        "shelf:two",
        "Two",
        180.0,
        "Mock",
        "thumb",
        BPM,
        similar=similar,
        seed_title=seed,
    )
    deck = PlaybackState(track, status, anchor=AT)
    heard = LibraryState((ONE, TWO), DOWNLOADS, listen_ref="shelf:two")
    assert audio_found(start, FOUND) == Outcome(
        start.put(deck).put(heard),
        effects=(SwapStream("memory:shelf:two", 180.0),),
        events=(DeckChanged(moved=False),),
    )


@pytest.mark.parametrize(
    ("deck", "transition"),
    [
        (PlaybackState(Track("mock:one", "one"), "playing"), "idle"),
        (PlaybackState(STREAM, "ended"), "idle"),
        (PlaybackState(STREAM, "playing"), "overlap"),
    ],
)
def test_another_track_an_ended_one_or_an_overlap_stays_on_the_deck(
    deck: PlaybackState, transition: Literal["idle", "overlap"]
) -> None:
    start = _start(deck).put(TransitionState(stage=transition))
    assert audio_found(start, FOUND) == Outcome(start)


def test_only_the_recording_on_the_deck_can_replace_its_stream() -> None:
    saved = replace(LINKED, tempo=BPM)
    old = State().put(LibraryState((saved,), (GOT,)))
    ask = PlayNow(url=LINK).apply(old).events[0]
    assert isinstance(ask, DeckAsked) and ask.track.tempo is None
    deck = PlaybackState(ask.track, "loading", starting=True)
    state = State().put(LibraryState((saved,))).put(deck)
    found = AudioFound(FindAudio(LINKED.id, lane="playback.swap"), "file")
    for video in (LINKED.youtube_id, "1234567891"):
        ready = play_stream(state, Resolved(Resolve(GOT.id), "stream", video))
        air = started(ready.state, 0, 0).state
        track = air[PlaybackState].track
        same = video == LINKED.youtube_id
        assert track and track.tempo == (BPM if same else None)
        late = air.put(old[LibraryState])
        assert bool(audio_found(late, found).effects) == same
