from dataclasses import replace

import pytest

from ritmelli.audio.effects import AdoptDeck, DeckEnded, DeckFailed, LoadDeck
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_deck_ended import deck_ended
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.queue.on_deck_failed_test import RUNNING
from ritmelli.features.queue.on_download_lost import download_lost
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.ops.keep_trying_test import SHELF
from ritmelli.features.queue.ops.near_end import STREAM_DROPPED
from ritmelli.features.queue.state import DownloadLost, QueueState
from ritmelli.kernel import Outcome, State, message
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.storage.effects import FindAudio

TRACK = Track("youtube:9DO79KC_qoE", "Two", 213.0, similar=True)
STREAM = LoadDeck(
    "https://a", 0.0, False, None, retry_before=213.0 - STREAM_DROPPED, lane="deck.load"
)
DENIED = DeckFailed(STREAM, "ffmpeg did not exit with code 0: 3436169992")
STATE = State().put(PlaybackState(TRACK, "loading", starting=True, load_sent=True))


def test_a_forbidden_stream_keeps_the_skip_waiting_for_the_file() -> None:
    retry = Resolve(
        TRACK.ref, similar=True, stream_error=DENIED.reason, lane="deck.load"
    )
    waiting = STATE.put(replace(STATE[PlaybackState], load_sent=False))
    assert deck_failed(STATE, DENIED) == Outcome(waiting, reply_on=retry)
    file = resolved(waiting, Resolved(retry, "saved.webm")).reply_on
    assert isinstance(file, LoadDeck)
    assert file == replace(STREAM, stream="saved.webm", keep_waveform=True)
    assert deck_failed(STATE, DeckFailed(file, "broken")).rejected is not None


def test_a_failed_file_can_still_leave_the_deck_waiting_for_a_save() -> None:
    job = replace(RUNNING, id=TRACK.ref, play=False)
    other = replace(RUNNING, play=False)
    saving = STATE.put(LibraryState(downloads=(job, other)))
    failed = DeckFailed(replace(STREAM, stream="saved.webm"), "broken")
    waiting = deck_failed(saving, failed).state
    assert waiting[PlaybackState].error is None
    main, separate = waiting[LibraryState].downloads
    assert separate == other
    ended = waiting.put(LibraryState(downloads=(replace(main, status="error"), other)))
    warning = message("ritmelli.features.devices", "devices.silent", name="C920")
    warned = ended.put(replace(ended[PlaybackState], error=warning))
    lost = DownloadLost(TRACK.ref, "save")
    assert download_lost(warned, lost).state[PlaybackState].track is None
    fresh, _ = load(waiting, TRACK, 0.0, False)
    assert fresh[LibraryState] == saving[LibraryState]
    fresh = fresh.put(LibraryState(downloads=(replace(job, status="error"), RUNNING)))
    assert download_lost(fresh, lost) == Outcome(fresh)


@pytest.mark.parametrize(
    "track", (replace(TRACK, similar=False), replace(TRACK, ref="mock:one"))
)
def test_an_unrelated_stream_gets_no_temporary_download(track: Track) -> None:
    deck = STATE.put(PlaybackState(track, "loading"))
    assert deck_failed(deck, DENIED).rejected is not None


def test_a_drop_reopens_the_prepared_file_at_the_last_position() -> None:
    playing = STATE.put(PlaybackState(TRACK, "playing"))
    again = deck_ended(playing, DeckEnded(STREAM, 10, 63.0))
    [asked] = again.effects
    assert isinstance(asked, Resolve)
    assert asked == Resolve(TRACK.ref, similar=True, lane="deck.load")
    saved = resolved(again.state, Resolved(asked, "saved.webm"))
    assert saved.reply_on == replace(
        STREAM, stream="saved.webm", start=63.0, keep_waveform=True
    )
    assert saved.state[QueueState].retrying == TRACK.ref


def test_a_saved_song_that_ends_early_is_asked_again_unless_it_was_a_file() -> None:
    playing = SHELF.put(PlaybackState(Track("shelf:r1", "Saved", 200.0), "playing"))
    loads = replace(STREAM, stream="C:/r1.mp3"), STREAM, AdoptDeck()
    asked = [deck_ended(playing, DeckEnded(each, 9, 150.0)).effects for each in loads]
    again = (FindAudio("r1", lane="deck.load"),)
    assert asked == [(), again, again]
    assert deck_ended(State(), DeckEnded(loads[0], 9, 0.0)).effects == ()
