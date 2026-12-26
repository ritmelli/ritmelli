from dataclasses import replace

from ritmelli.audio.effects import LoadDeck, PrepareTransition
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_audio_found import audio_found
from ritmelli.features.transition.on_resolved_test import FINDING, PLANNING, TWO
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import AudioFound, FindAudio

QUEUE = QueueState(items=(Entry("q2", "shelf:r2", "Two"),))
FOUND = AudioFound(FindAudio("r2", lane="transition.next"), "memory:shelf:r2")


def test_the_file_of_a_record_prepares_the_next_track_with_its_loudness() -> None:
    state = State().put(LibraryState(shelf=(TWO,))).put(QUEUE).put(FINDING)
    load = LoadDeck("memory:shelf:r2", 0.0, False, -9.0, "youtube:abcdefghijk")
    prepared = PrepareTransition(load, lane="transition.plan")
    assert audio_found(state, FOUND) == Outcome(
        state.put(PLANNING), effects=(prepared,)
    )


def test_the_answer_for_a_song_back_at_the_front_leaves_nothing_to_ask() -> None:
    for burst in ("changed", "asked"):
        state = State().put(QUEUE).put(replace(FINDING, burst=burst))
        found = audio_found(state, FOUND).state
        assert found[TransitionState] == replace(PLANNING, burst="asked")
