from dataclasses import replace

from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.queue.on_audio_missing import audio_missing
from ritmelli.features.queue.on_audio_missing_test import MISSING
from ritmelli.features.queue.ops.keep_trying import keep_trying
from ritmelli.features.queue.ops.keep_trying_test import AGAIN, DOWN, MINE
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def _saved_and_gone(ref: str, /) -> tuple[State, State]:
    record = Record("r1", "Mine", 200.0, "queued00001", None, None, "")
    job = Download(ref, "download", "Mine", "done", 1.0, None, "r1", False, 0.0)
    saved = State().put(LibraryState(shelf=(record,), downloads=(job,)))
    went = went_on(saved.put(QueueState((replace(MINE, ref=ref),))))
    assert went is not None
    return went.state, audio_missing(went.state, MISSING).state


SAVED_AND_GONE = (*_saved_and_gone(MINE.ref), *_saved_and_gone("youtube:link"))


def test_a_saved_song_that_fails_waits_on_the_deck_and_not_in_the_queue_too() -> None:
    for state in SAVED_AND_GONE:
        done = keep_trying(state, DOWN)
        assert done and done.effects == AGAIN
        assert done.state[QueueState].items == ()
