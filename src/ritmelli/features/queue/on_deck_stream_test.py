from dataclasses import replace

import pytest

from ritmelli.audio.effects import DeckEnded, DeckFailed, LoadDeck
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.load import load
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


@pytest.mark.parametrize("similar", (True, False))
def test_a_forbidden_stream_keeps_the_deck_waiting_for_the_file(similar: bool) -> None:
    track = replace(TRACK, similar=similar)
    sent = STATE.put(replace(STATE[PlaybackState], track=track))
    retry = Resolve(
        TRACK.ref, similar=similar, stream_error=DENIED.reason, lane="deck.load"
    )
    waiting = sent.put(replace(sent[PlaybackState], load_sent=False))
    assert deck_failed(sent, DENIED) == Outcome(waiting, reply_on=retry)
    file = resolved(waiting, Resolved(retry, "saved.webm")).reply_on
    assert isinstance(file, LoadDeck)
    assert file == replace(STREAM, stream="saved.webm", keep_waveform=True)
    failed = deck_failed(sent, DeckFailed(file, "broken"))
    assert failed.rejected is not None and failed.reply_on is None


@pytest.mark.parametrize("similar", (True, False))
def test_a_failed_file_can_still_leave_the_deck_waiting_for_a_save(
    similar: bool,
) -> None:
    track = replace(TRACK, similar=similar)
    job = replace(RUNNING, id=TRACK.ref, play=False)
    other = replace(RUNNING, play=False)
    sent = STATE.put(replace(STATE[PlaybackState], track=track))
    saving = sent.put(LibraryState(downloads=(job, other)))
    assert (deck_failed(saving, DENIED).reply_on is not None) == similar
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
    fresh, _ = load(waiting, track, 0.0, False)
    assert fresh[LibraryState] == saving[LibraryState]
    fresh = fresh.put(LibraryState(downloads=(replace(job, status="error"), RUNNING)))
    assert download_lost(fresh, lost) == Outcome(fresh)


def test_a_live_video_gets_no_temporary_download() -> None:
    live = replace(TRACK, similar=False, duration=None)
    assert deck_failed(STATE.put(PlaybackState(live)), DENIED).rejected is not None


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
