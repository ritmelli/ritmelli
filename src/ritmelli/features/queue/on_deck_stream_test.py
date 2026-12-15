from dataclasses import replace

import pytest

from ritmelli.audio.effects import DeckEnded, DeckFailed, LoadDeck
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_deck_ended import deck_ended
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.queue.on_deck_failed_test import RUNNING
from ritmelli.features.queue.on_download_lost import download_lost
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.state import DownloadLost, QueueState
from ritmelli.kernel import Outcome, State, message
from ritmelli.sources.effects import Resolve, Resolved

TRACK = Track("youtube:9DO79KC_qoE", "Two", 213.0, similar=True)
STREAM = LoadDeck("https://stream.invalid/audio", 0.0, False, None, lane="deck.load")
DENIED = DeckFailed(STREAM, "ffmpeg did not exit with code 0: 3436169992")
STATE = State().put(PlaybackState(TRACK, "loading", starting=True, load_sent=True))


def test_a_forbidden_stream_keeps_the_skip_waiting_for_the_file() -> None:
    retry = Resolve(
        TRACK.ref, similar=True, stream_error=DENIED.reason, lane="deck.load"
    )
    waiting = STATE.put(replace(STATE[PlaybackState], load_sent=False))
    assert deck_failed(STATE, DENIED) == Outcome(waiting, reply_on=retry)
    save = replace(RUNNING, id=TRACK.ref, play=False, status="error")
    lost = DownloadLost(TRACK.ref, "save")
    saving = waiting.put(LibraryState(downloads=(save,)))
    assert download_lost(saving, lost) == Outcome(saving)
    manual = replace(waiting[PlaybackState], track=replace(TRACK, similar=False))
    assert download_lost(saving.put(manual), lost).effects
    file = resolved(waiting, Resolved(retry, "saved.webm")).reply_on
    assert isinstance(file, LoadDeck)
    assert file == replace(STREAM, stream="saved.webm")
    assert deck_failed(STATE, DeckFailed(file, "broken")).rejected is not None


def test_a_separate_save_does_not_hide_the_loss_of_a_play_download() -> None:
    save = replace(RUNNING, play=False, status="error")
    jobs = (save, replace(RUNNING, id=TRACK.ref, status="error"))
    loading = PlaybackState(TRACK, "loading", starting=True)
    state = State().put(loading).put(LibraryState(downloads=jobs))
    lost = download_lost(state, DownloadLost(TRACK.ref, "failed"))
    assert lost.effects


def test_a_failed_file_can_still_leave_the_deck_waiting_for_a_save() -> None:
    job = replace(RUNNING, id=TRACK.ref, play=False)
    other = replace(RUNNING, play=False)
    saving = STATE.put(LibraryState(downloads=(job, other)))
    failed = DeckFailed(replace(STREAM, stream="saved.webm"), "broken")
    waiting = deck_failed(saving, failed).state
    assert waiting[PlaybackState].error is None
    needed, separate = waiting[LibraryState].downloads
    assert separate == other
    ended = waiting.put(LibraryState(downloads=(replace(needed, status="error"),)))
    warning = message("ritmelli.features.devices", "devices.silent", name="C920")
    warned = ended.put(replace(ended[PlaybackState], error=warning))
    after = download_lost(warned, DownloadLost(TRACK.ref, "save")).state
    assert after[PlaybackState].track is None


@pytest.mark.parametrize(
    "track", (replace(TRACK, similar=False), replace(TRACK, ref="mock:one"))
)
def test_an_unrelated_stream_gets_no_temporary_download(track: Track) -> None:
    deck = STATE.put(PlaybackState(track, "loading"))
    assert deck_failed(deck, DENIED).rejected is not None
    library = LibraryState(downloads=(replace(RUNNING, id=TRACK.ref, play=False),))
    assert deck_failed(deck.put(library), DENIED).state[LibraryState] == library


def test_a_drop_reopens_the_prepared_file_at_the_last_position() -> None:
    playing = STATE.put(PlaybackState(TRACK, "playing"))
    again = deck_ended(playing, DeckEnded(STREAM, 10, 63.0))
    [asked] = again.effects
    assert isinstance(asked, Resolve)
    assert asked == Resolve(TRACK.ref, similar=True, lane="deck.load")
    saved = resolved(again.state, Resolved(asked, "saved.webm"))
    assert saved.reply_on == replace(STREAM, stream="saved.webm", start=63.0)
    assert saved.state[QueueState].retrying == TRACK.ref
