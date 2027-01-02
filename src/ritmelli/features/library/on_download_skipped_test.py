from dataclasses import replace

import pytest

from ritmelli.features.library.on_download_failed_test import START, THREE, TWO
from ritmelli.features.library.on_download_skipped import download_skipped
from ritmelli.features.library.on_downloads_left_test import HERE
from ritmelli.features.library.ops.download import download
from ritmelli.features.library.state import Download, DownloadAsked, LibraryState
from ritmelli.features.playback.ops.load import using_save
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.state import DeckAsked
from ritmelli.kernel import Event, Outcome, State
from ritmelli.sources.effects import DownloadAudio, DownloadSkipped
from ritmelli.storage.effects import SaveShelf

SENT = DownloadAudio(TWO, TWO)
SAVED = SaveShelf((), asked=(DownloadAsked(TWO, "Two", save=True),))
RECORDING = Download(TWO, "endless", "Two", "running", 0.0, None, None, False, 0.0)
LIVE = Track(TWO, "Two")
LEFT = PlaybackState(LIVE, "paused", repeat=True, anchor=Anchor(0, 9.0), starting=True)
OPENING = replace(LEFT, status="loading")


@pytest.mark.parametrize(
    ("deck", "asked"),
    (
        (LEFT, (DeckAsked(LIVE, 9.0, True, paused=True),)),
        (OPENING, (DeckAsked(LIVE, 9.0, True),)),
        (replace(LEFT, track=Track(THREE.id, "Three")), ()),
    ),
)
def test_a_live_stream_that_only_plays_leaves_no_record_and_a_deck_left_to_it_asks(
    deck: PlaybackState, asked: tuple[Event, ...]
) -> None:
    start = START.put(replace(START[LibraryState], shelf=(HERE,))).put(deck)
    after = start.put(LibraryState(shelf=(HERE,), downloads=(THREE,)))
    saved = SaveShelf((HERE,), ended=(TWO,))
    assert download_skipped(start, DownloadSkipped(SENT)) == Outcome(
        after, effects=(saved,), events=asked
    )


@pytest.mark.parametrize(
    ("saves", "left"), (((False, True), False), ((True, False), True))
)
def test_a_live_stream_that_a_person_asked_to_save_records_also_when_it_plays(
    saves: tuple[bool, ...], left: bool
) -> None:
    state = State().put(LibraryState(downloads=(THREE,))).put(OPENING)
    for save in saves:
        state, _ = download(state, TWO, "Two", save)
    state = using_save(state, LIVE, left)
    recording = replace(RECORDING, play=left)
    after = state.put(LibraryState(downloads=(THREE, recording)))
    assert download_skipped(state, DownloadSkipped(SENT)) == Outcome(
        after,
        effects=(replace(SENT, endless=True),),
        events=(DeckAsked(LIVE, 9.0, True),) if left else (),
    )
    for save in saves:
        assert download(after, TWO, "Again", save) == (after, (SAVED,))


def test_a_play_keeps_no_ask_of_a_save_that_failed_or_ended() -> None:
    asked = SaveShelf((), asked=(DownloadAsked(TWO, "Again"),))
    again = replace(RECORDING, kind="download", label="Again")
    after = State().put(LibraryState(downloads=(again,)))
    for status in ("error", "done"):
        job = replace(RECORDING, status=status)
        state = State().put(LibraryState(downloads=(job,)))
        assert download(state, TWO, "Again") == (after, (asked, SENT))
