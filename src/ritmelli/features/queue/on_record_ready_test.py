from dataclasses import replace

from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.ops.paused import paused
from ritmelli.features.playback.ops.stopped import stopped
from ritmelli.features.playback.state import Anchor, PlaybackState
from ritmelli.features.queue.on_download_lost import download_lost
from ritmelli.features.queue.on_download_lost_test import DROPPED, LOADING, LOST, TWO
from ritmelli.features.queue.on_record_ready import record_ready
from ritmelli.features.queue.ops.renamed import renamed
from ritmelli.features.queue.state import RecordReady
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, Result, State
from ritmelli.storage.effects import FindAudio

VIDEO = TWO.removeprefix("youtube:")
MINE = Record(VIDEO, "Mine", 180.0, VIDEO, None, None, "")
STREAM = replace(DROPPED, similar=True, seed_title="Mix")
DECK = replace(LOADING, track=STREAM, anchor=Anchor(0, 0.0))
RESTORED = State().put(LibraryState((MINE,))).put(DECK)
READY = RecordReady(STREAM.ref, MINE, DECK.error)


def test_the_file_takes_the_latest_position_repeat_and_pause_after_undo() -> None:
    track = replace(
        STREAM, ref=f"shelf:{VIDEO}", title="Mine", duration=180.0, video=VIDEO
    )
    find = FindAudio(VIDEO, lane="deck.load")
    loading = replace(DECK, track=track, error=None)
    moved = (DeckChanged(moved=True),)
    expected = Outcome[Result](RESTORED.put(loading), (find,), moved)
    assert download_lost(RESTORED, LOST) == Outcome(RESTORED)
    assert record_ready(RESTORED, READY) == expected
    deleted = RESTORED.put(LibraryState())
    assert record_ready(deleted, READY).effects == (find,)
    at = Anchor(0, 42.0)
    held, _ = paused(RESTORED.put(replace(DECK, anchor=at, repeat=True)))
    ready = replace(loading, status="paused", anchor=at, repeat=True)
    assert record_ready(held, READY) == replace(expected, state=held.put(ready))


def test_stop_or_a_new_load_between_undo_and_the_file_wins() -> None:
    quiet, _ = stopped(RESTORED)
    assert record_ready(quiet, READY) == Outcome(quiet)
    again = RESTORED.put(replace(DECK, error=None))
    assert record_ready(again, READY) == Outcome(again)
    other = RESTORED.put(replace(DECK, track=replace(STREAM, ref="mock:other")))
    assert record_ready(other, READY) == Outcome(other)
    playing = RESTORED.put(replace(DECK, status="playing", starting=False))
    assert record_ready(playing, READY) == Outcome(playing)
    unknown = RESTORED.put(replace(DECK, anchor=None))
    assert record_ready(unknown, READY) == Outcome(unknown)


def test_a_rename_during_the_wait_reaches_the_loaded_track() -> None:
    edited = replace(MINE, title="Edited")
    updated = renamed(RESTORED.put(LibraryState((edited,))), edited)
    track = record_ready(updated, READY).state[PlaybackState].track
    assert track and track.ref == f"shelf:{VIDEO}" and track.title == edited.title
