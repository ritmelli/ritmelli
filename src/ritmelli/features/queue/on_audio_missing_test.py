from dataclasses import replace

import pytest

from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_audio_missing import audio_missing
from ritmelli.features.queue.on_deck_failed_test import STOPPED
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Message, Outcome, Rejected, State
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import AudioMissing, FindAudio

MISSING = AudioMissing(FindAudio("R2", lane="deck.load"))
TWO = Record("R2", "Two", 180.0, "AbcdefghijK", None, None, "2026-01-01")
LINKED = replace(TWO, youtube_id="audio~ea8baab0")
LINK = "youtube:https://example.com/audio.wav"
BROUGHT = Download(LINK, "download", "", "done", 1.0, None, "R2", False, 0.0)
PLAIN = "youtube:http://example.com/audio.wav"
OTHER = replace(BROUGHT, id="youtube:https://example.com/other", record_id="R1")
VIDEO = "youtube:AbcdefghijK"
LIVE = "youtube:https://www.youtube.com/live/AbcdefghijK"


@pytest.mark.parametrize(
    "library",
    [
        LibraryState(shelf=(replace(TWO, youtube_id=None),)),
        LibraryState(shelf=(LINKED,)),
    ],
)
def test_a_record_with_no_audio_file_leaves_the_deck_and_says_what_to_do(
    library: LibraryState,
) -> None:
    start = State().put(library)
    deck = start.put(PlaybackState(Track("shelf:R2", "Gone")))
    why = {"title": "Gone"}
    text = 'Couldn\'t play "Gone" (no audio file). Delete the record and download it again.'
    assert audio_missing(deck, MISSING) == Outcome(
        start.put(PlaybackState(error=Message("queue.audio_missing", why, text))),
        effects=STOPPED,
        events=(DeckChanged(moved=True),),
        rejected=Rejected("queue.audio_missing", **why),
    )


@pytest.mark.parametrize(
    ("record", "downloads", "ref", "similar"),
    [
        (TWO, (), VIDEO, False),
        (TWO, (replace(BROUGHT, id=LIVE),), VIDEO, True),
        (LINKED, (OTHER, BROUGHT), LINK, False),
        (replace(TWO, youtube_id=None), (replace(BROUGHT, id=PLAIN),), PLAIN, False),
    ],
)
def test_a_record_whose_file_is_gone_plays_from_its_video_or_download_link(
    record: Record, downloads: tuple[Download, ...], ref: str, similar: bool
) -> None:
    track = Track("shelf:R2", "Mine", 181.0, "Channel", similar=similar)
    deck = PlaybackState(track, "loading", anchor=Anchor(0, 42.0), starting=True)
    start = State().put(LibraryState(shelf=(record,), downloads=downloads))
    streamed = replace(deck, track=replace(track, ref=ref))
    assert audio_missing(start.put(deck), MISSING) == Outcome(
        start.put(streamed), reply_on=Resolve(ref, lane="deck.load", similar=similar)
    )
