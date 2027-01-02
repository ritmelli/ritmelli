from dataclasses import replace

import pytest

from ritmelli.audio.effects import NO_AUDIO
from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_audio_missing import audio_missing
from ritmelli.features.queue.on_deck_ended_test import Q1
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.queue.on_deck_failed_test import FORBIDDEN, STOPPED
from ritmelli.features.queue.state import QueueState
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
    at = Anchor(0, 42.0)
    deck = PlaybackState(track, "paused", None, similar, at, starting=True)
    library = LibraryState(shelf=(TWO,), listen_ref="shelf:R2")
    queue, ref = QueueState((Q1,), retries=1), "youtube:AbcdefghijK"
    start = State().put(library).put(queue)
    streamed = replace(deck, track=replace(track, ref=ref))
    heard = start.put(replace(library, listen_ref=ref))
    asked = Resolve(ref, lane="deck.load", similar=similar)
    gone = audio_missing(start.put(deck), MISSING)
    silent = replace(FORBIDDEN, reason=NO_AUDIO)
    broken = deck_failed(start.put(replace(deck, load_sent=True)), silent)
    for done in (gone, broken):
        assert done == Outcome(heard.put(streamed), reply_on=asked)
