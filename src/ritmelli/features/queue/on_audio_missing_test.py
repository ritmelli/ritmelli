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
LINKED = replace(TWO, youtube_id="two.mp3~ea8baab0")
LINK = "youtube:https://example.com/two.mp3"
BROUGHT = Download(LINK, "download", "", "done", 1.0, None, "R2", False, 0.0)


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


@pytest.mark.parametrize("similar", [False, True])
def test_a_record_of_a_video_whose_file_is_gone_plays_from_its_stream(
    similar: bool,
) -> None:
    track = Track("shelf:R2", "Mine", 181.0, "Channel", similar=similar)
    deck = PlaybackState(track, "loading", anchor=Anchor(0, 42.0), starting=True)
    start, ref = State().put(LibraryState(shelf=(TWO,))), "youtube:AbcdefghijK"
    if similar:
        start = start.put(LibraryState((TWO,), (BROUGHT,)))
    streamed = replace(deck, track=replace(track, ref=ref))
    assert audio_missing(start.put(deck), MISSING) == Outcome(
        start.put(streamed), reply_on=Resolve(ref, lane="deck.load", similar=similar)
    )


@pytest.mark.parametrize("link", [LINK, "youtube:http://example.com/audio.wav"])
def test_a_missing_record_plays_only_its_own_link(link: str) -> None:
    other = replace(BROUGHT, id="youtube:https://example.com/other", record_id="R1")
    stored = replace(BROUGHT, id=f"youtube:{LINKED.youtube_id}")
    downloads = (other, stored, replace(BROUGHT, id=link))
    record = LINKED if link == LINK else replace(TWO, youtube_id=None)
    shelf = State().put(LibraryState((record,), downloads))
    track = Track("shelf:R2", "Mine")
    missed = audio_missing(shelf.put(PlaybackState(track)), MISSING)
    assert missed.reply_on == Resolve(link, lane="deck.load")
    assert missed.state[PlaybackState].track == replace(track, ref=link)
