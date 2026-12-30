from dataclasses import replace

import pytest

from ritmelli.audio.effects import DeckFailed, LoadDeck
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.queue.on_deck_failed_test import RUNNING
from ritmelli.features.queue.on_deck_stream_test import DENIED, STATE, STREAM, TRACK
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.kernel import Outcome
from ritmelli.sources.effects import Resolve, Resolved

LINK = "youtube:https://www.youtube.com/live/9DO79KC_qoE"
SONG = replace(TRACK, ref=LINK, similar=False, video=TRACK.ref[8:])
BACKUP = Resolve(TRACK.ref, stream_error=DENIED.reason, lane="deck.load")
DECK = STATE.put(replace(STATE[PlaybackState], track=SONG))


@pytest.mark.parametrize(
    ("stream", "start", "attempt"),
    (("https://a", 0.0, 1), ("https://a", 63.0, 2), ("part.webm", 0.0, 2)),
)
def test_a_requested_song_with_no_audio_waits_for_its_download(
    monkeypatch: pytest.MonkeyPatch, stream: str, start: float, attempt: int
) -> None:
    failed = replace(DENIED, of=replace(STREAM, stream=stream, start=start))
    backup = replace(BACKUP, attempt=attempt)
    waiting = DECK.put(replace(DECK[PlaybackState], load_sent=False))
    with monkeypatch.context() as growing:
        growing.setattr(LoadDeck, "streaming", True)
        assert deck_failed(DECK, failed) == Outcome(waiting, reply_on=backup)
    load = resolved(waiting, Resolved(backup, "saved.webm")).reply_on
    assert isinstance(load, LoadDeck)
    assert deck_failed(waiting, DeckFailed(load, "broken")).rejected is not None


def test_a_song_waits_for_its_own_save_and_downloads_again_once_that_failed() -> None:
    save = replace(RUNNING, id=LINK)
    waits = deck_failed(DECK.put(LibraryState(downloads=(save,))), DENIED)
    assert waits.result == NowPlaying(LINK, SONG.title) and waits.reply_on is None
    lost = DECK.put(LibraryState(downloads=(replace(save, status="error"),)))
    assert deck_failed(lost, DENIED).reply_on == BACKUP
