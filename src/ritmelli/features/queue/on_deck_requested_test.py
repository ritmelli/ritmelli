from dataclasses import replace

import pytest

from ritmelli.audio.effects import NO_AUDIO, DeckFailed, LoadDeck
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.on_deck_ended_test import Q1
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.queue.on_deck_failed_test import RUNNING
from ritmelli.features.queue.on_deck_stream_test import DENIED, STATE, STREAM, TRACK
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Outcome
from ritmelli.sources.effects import Resolve, Resolved

LINK = "youtube:https://www.youtube.com/live/9DO79KC_qoE"
SONG = replace(TRACK, ref=LINK, similar=False, video=TRACK.ref[8:])
BACKUP = Resolve(TRACK.ref, stream_error=DENIED.reason, lane="deck.load")
DECK = STATE.put(replace(STATE[PlaybackState], track=SONG))
SILENT = replace(DENIED, reason=NO_AUDIO)


def test_a_cut_song_with_no_sound_left_gives_way_and_a_refused_one_waits() -> None:
    cut = DECK.put(QueueState((Q1,), retrying=LINK))
    assert deck_failed(cut, SILENT).effects == (Resolve(Q1.ref, lane="deck.load"),)
    assert deck_failed(cut, DENIED).reply_on == BACKUP


@pytest.mark.parametrize("items,retrying", (((), LINK), ((Q1,), None)))
def test_a_silent_song_with_nothing_queued_or_not_cut_waits_for_its_download(
    items: tuple[Entry, ...], retrying: str | None
) -> None:
    silent = deck_failed(DECK.put(QueueState(items, retrying=retrying)), SILENT)
    assert silent.reply_on == replace(BACKUP, stream_error=NO_AUDIO)


@pytest.mark.parametrize("start", (0.0, 63.0))
def test_a_requested_song_waits_for_its_download_and_keeps_why_its_stream_failed(
    monkeypatch: pytest.MonkeyPatch, start: float
) -> None:
    whole = replace(BACKUP, attempt=2)
    backup = whole if start else BACKUP
    failed = replace(DENIED, of=replace(STREAM, start=start))
    waiting = DECK.put(replace(DECK[PlaybackState], load_sent=False, backup=(backup,)))
    assert deck_failed(DECK, failed) == Outcome(waiting, reply_on=backup)
    load = resolved(waiting, Resolved(backup, "saved.webm")).reply_on
    assert isinstance(load, LoadDeck)
    broken = DeckFailed(load, "broken")
    assert deck_failed(waiting, broken).rejected is not None
    monkeypatch.setattr(LoadDeck, "streaming", True)
    assert deck_failed(waiting, broken).reply_on == whole


def test_a_song_waits_for_its_own_save_but_for_no_endless_one() -> None:
    save = replace(RUNNING, id=LINK, kind="save")
    waits = deck_failed(DECK.put(LibraryState(downloads=(save,))), DENIED)
    assert waits.result == NowPlaying(LINK, SONG.title) and waits.reply_on is None
    endless = LibraryState(downloads=(replace(save, kind="endless"),))
    assert deck_failed(DECK.put(endless), DENIED).reply_on == BACKUP
