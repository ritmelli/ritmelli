from ritmelli.audio.effects import LoadDeck, PrepareTransition
from ritmelli.features.library.ops.let_go import Located
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_audio_found import audio_found
from ritmelli.features.transition.on_resolved_test import FINDING, PLANNING, TWO
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import AudioFound, FindAudio


def test_the_file_of_a_record_prepares_the_next_track_with_its_loudness() -> None:
    queue = QueueState(items=(Entry("q2", "shelf:r2", "Two"),))
    prior = Located(TWO, (), phase="waiting")
    library = LibraryState(shelf=(TWO,), removed=(prior,))
    state = State().put(library).put(queue).put(FINDING)
    found = AudioFound(FindAudio("r2", lane="transition.next"), "memory:shelf:r2")
    load = LoadDeck("memory:shelf:r2", 0.0, False, -9.0, "youtube:abcdefghijk")
    prepared = PrepareTransition(load, lane="transition.plan")
    held = Located(TWO, (), phase="waiting", readers=(found.stream,))
    after = state.put(PLANNING).put(LibraryState((TWO,), removed=(held,)))
    assert audio_found(state, found) == Outcome(after, effects=(prepared,))
