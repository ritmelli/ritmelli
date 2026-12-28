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
from ritmelli.features.queue.on_resolve_failed import resolve_failed
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.state import DownloadLost, QueueState
from ritmelli.kernel import Outcome, State, message
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed

TRACK = Track("youtube:9DO79KC_qoE", "Two", 213.0, similar=True)
STREAM = LoadDeck("https://stream.invalid/audio", 0.0, False, None, lane="deck.load")
DENIED = DeckFailed(STREAM, "ffmpeg did not exit with code 0: 3436169992")
STATE = State().put(PlaybackState(TRACK, "loading", starting=True, load_sent=True))


def test_a_forbidden_stream_keeps_the_skip_waiting_for_the_file() -> None:
    retry = Resolve(
        TRACK.ref, similar=True, stream_error=DENIED.reason, lane="deck.load"
    )
    waiting = STATE.put(replace(STATE[PlaybackState], load_sent=False, backup=(retry,)))
    assert deck_failed(STATE, DENIED) == Outcome(waiting, reply_on=retry)
    file = resolved(waiting, Resolved(retry, "saved.webm")).reply_on
    assert isinstance(file, LoadDeck)
    assert file == replace(STREAM, stream="saved.webm", keep_waveform=True)
    assert deck_failed(STATE, DeckFailed(file, "broken")).rejected is not None


def test_a_failed_file_can_still_leave_the_deck_waiting_for_a_save() -> None:
    job = replace(RUNNING, id=TRACK.ref, play=False)
    other = replace(RUNNING, play=False)
    saving = STATE.put(LibraryState(downloads=(job, other)))
    assert deck_failed(saving, DENIED).reply_on is not None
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


def test_a_save_replaces_a_refused_stream_even_when_the_saved_audio_fails() -> None:
    ref = TRACK.ref
    state, _ = load(STATE, Track(ref, "Two", 180.0), 0, False)
    live = resolved(state, Resolved(Resolve(ref), STREAM.stream))
    assert live.reply_on == STREAM and deck_failed(live.state, DENIED).rejected
    refused = DeckFailed(replace(STREAM, stream_duration=213.0), "403")
    link = Track("youtube:https://youtube.com/live/9DO79KC_qoE", "Two", 213.0)
    assert deck_failed(state.put(PlaybackState(link)), refused).rejected
    saving = LibraryState(downloads=(replace(RUNNING, id=ref, play=False),))
    assert not deck_failed(state.put(saving), refused).reply_on
    waiting = deck_failed(state, refused)
    backup = Resolve(ref, stream_error="403", lane="deck.load")
    assert waiting.reply_on == backup == waiting.state[PlaybackState].backup[0]
    assert deck_failed(waiting.state, refused).rejected
    lost = resolve_failed(waiting.state.put(saving), ResolveFailed(backup, "403"))
    assert lost.rejected and lost.rejected.key == "kernel.superseded"
    assert not lost.state[PlaybackState].backup
    saved, _ = load(lost.state, Track(f"shelf:{ref[8:]}", "Two"), 0, False)
    broken = deck_failed(saved, DeckFailed(replace(STREAM, stream="file"), "decode"))
    assert broken.rejected and broken.rejected.key == "queue.play_failed"


def test_a_drop_reopens_the_prepared_file_at_the_last_position() -> None:
    playing = STATE.put(PlaybackState(TRACK, "playing"))
    again = deck_ended(playing, DeckEnded(STREAM, 10, 63.0))
    awaited = deck_failed(again.state, DENIED).state
    failed = ResolveFailed(awaited[PlaybackState].backup[0], "timed out")
    assert not resolve_failed(awaited, failed).state[PlaybackState].backup
    [asked] = again.effects
    assert isinstance(asked, Resolve)
    assert asked == Resolve(TRACK.ref, similar=True, lane="deck.load")
    saved = resolved(again.state, Resolved(asked, "saved.webm"))
    assert saved.reply_on == replace(
        STREAM, stream="saved.webm", start=63.0, keep_waveform=True
    )
    assert saved.state[QueueState].retrying == TRACK.ref
