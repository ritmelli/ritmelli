from dataclasses import replace

import pytest

from ritmelli.audio.effects import DeckEnded, DeckStarted, LoadDeck
from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_audio_missing import audio_missing
from ritmelli.features.queue.on_deck_ended import deck_ended
from ritmelli.features.queue.on_deck_failed_test import STOPPED
from ritmelli.features.queue.on_deck_started import deck_started
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.went_back import went_back
from ritmelli.features.queue.skip import Skip
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Message, Outcome, Rejected, State
from ritmelli.sources.effects import Resolve, Resolved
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
    answer = Resolved(Resolve(link, lane="deck.load"), "a")
    assert missed.reply_on == answer.of
    deck = resolved(missed.state, replace(answer, id=record.youtube_id)).state
    saved = replace(track, video=link.removeprefix("youtube:"))
    retired = retire(deck)[0]
    assert retired[QueueState].history == (saved,)
    if record.youtube_id:
        stream = replace(track, ref=link, video=record.youtube_id)
        assert deck[PlaybackState].track == stream
        moved = LibraryState((record,), (other, replace(BROUGHT, record_id="R1")))
        assert retire(deck.put(moved))[0][QueueState].history == (saved,)
        left = retired.put(PlaybackState()).put(LibraryState((record,)))
        retry = went_back(left, False).state
        assert audio_missing(retry, MISSING).reply_on == answer.of
        assert resolved(retry, answer).state[PlaybackState].track == stream
        error = Rejected("queue.audio_missing", title="Mine")
        assert audio_missing(retry.put(moved), MISSING).rejected == error
        for library in (moved, LibraryState()):
            assert resolved(retry.put(library), answer).rejected == error
        assert resolved(retry, replace(answer, id="1234567891")).rejected == error
        _replay_and_retry(deck, saved, answer, moved, error)
    else:
        direct = shelf.put(LibraryState((replace(TWO, youtube_id=saved.video),)))
        raw = audio_missing(direct.put(PlaybackState(track)), MISSING)
        assert raw.reply_on == answer.of
        ready = resolved(raw.state, replace(answer, id="123")).state
        assert ready[PlaybackState].track == replace(track, ref=link, video="123")


def _replay_and_retry(
    deck: State, saved: Track, answer: Resolved, moved: LibraryState, error: Rejected
) -> None:
    older = QueueState(history=(Track("mock:one", "One"),))
    prior = went_back(deck.put(older), False)
    (entry,) = prior.state[QueueState].items
    assert (entry.ref, entry.video) == (saved.ref, saved.video)
    skip = Skip().apply(prior.state)
    assert skip.reply_on == MISSING.of
    lookup = audio_missing(skip.state, MISSING)
    assert lookup.reply_on == answer.of
    changed = replace(answer, id="1234567891")
    assert resolved(lookup.state, changed).rejected == error
    load = resolved(lookup.state, replace(answer, duration=180.0))
    assert isinstance(load.reply_on, LoadDeck)
    air = deck_started(load.state, DeckStarted(load.reply_on, 0, 0))
    drop = deck_ended(air.state, DeckEnded(load.reply_on, 1, 37))
    assert drop.effects == (answer.of,)
    refused = resolved(drop.state, changed)
    assert refused.rejected == error and refused.state[QueueState].retrying is None
    assert resolved(drop.state.put(moved), answer).rejected == error
    resume = resolved(drop.state, answer).reply_on
    assert isinstance(resume, LoadDeck) and resume.start == 37
