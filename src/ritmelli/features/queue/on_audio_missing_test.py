from dataclasses import replace

import pytest

from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_audio_missing import audio_missing
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.queue.on_deck_failed_test import FORBIDDEN, STOPPED
from ritmelli.features.queue.on_position_read_test import ONE
from ritmelli.features.queue.ops.advance_test import Q1
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Message, Outcome, Rejected, State
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import AudioMissing, FindAudio

MISSING = AudioMissing(FindAudio("R2", lane="deck.load"))
TWO = Record("R2", "Two", 180.0, "AbcdefghijK", None, None, "2026-01-01")
LINKED = replace(TWO, youtube_id="two.mp3~ea8baab0")
URL = "https://example.com/two.mp3"
LINK = f"youtube:{URL}"
BROUGHT = Download(LINK, "download", "", "done", 1.0, None, "R2", False, 0.0)


@pytest.mark.parametrize(
    "library",
    [
        LibraryState(shelf=(replace(TWO, youtube_id=None),)),
        LibraryState(shelf=(LINKED,)),
        LibraryState(shelf=(LINKED,), downloads=(BROUGHT,)),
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
def test_a_record_whose_file_is_gone_or_does_not_play_goes_on_from_its_stream(
    similar: bool,
) -> None:
    track = Track("shelf:R2", "Mine", 181.0, "Channel", similar=similar)
    status = "loading" if similar else "paused"
    deck = PlaybackState(track, status, None, True, Anchor(0, 42.0), starting=True)
    library = LibraryState(shelf=(TWO,), listen_ref="shelf:R2")
    queue = QueueState((Q1,), retrying="shelf:R2", retries=1)
    start, ref = State().put(library).put(queue), "youtube:AbcdefghijK"
    streamed = replace(deck, track=replace(track, ref=ref))
    heard = start.put(replace(library, listen_ref=ref))
    asked = Resolve(ref, lane="deck.load", similar=similar)
    gone = audio_missing(start.put(deck), MISSING)
    broken = deck_failed(start.put(replace(deck, load_sent=True)), FORBIDDEN)
    for done in (gone, broken):
        assert done == Outcome(heard.put(streamed), reply_on=asked)


def test_a_record_asks_for_its_link_and_one_deleted_as_it_waits_gives_way() -> None:
    track = Track("shelf:R2", "Mine", 181.0)
    deck = PlaybackState(track, "loading", anchor=Anchor(0, 42.0), starting=True)
    other = replace(LINKED, id="R1", link="https://example.com/one.mp3")
    shelf = LibraryState(shelf=(other, replace(LINKED, link=URL)))
    start = State().put(shelf).put(deck)
    asked = Resolve(LINK, lane="deck.load")
    assert audio_missing(start, MISSING) == Outcome(start, reply_on=asked)
    kept = QueueState(items=(Q1,))
    gone = start.put(LibraryState()).put(replace(kept, retrying=track.ref, retries=1))
    went = audio_missing(gone, MISSING).state
    assert (went[PlaybackState].track, went[QueueState]) == (ONE, QueueState())
    paused = gone.put(replace(deck, status="paused"))
    for each in (paused, gone.put(kept), gone.put(kept).put(PlaybackState())):
        left = audio_missing(each, MISSING).state
        assert (left[PlaybackState].track, left[QueueState]) == (None, kept)
