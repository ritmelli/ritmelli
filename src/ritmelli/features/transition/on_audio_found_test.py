from dataclasses import replace

from ritmelli.audio.effects import LoadDeck, PrepareTransition
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.near_end import STREAM_DROPPED
from ritmelli.features.queue.ops.retry import STREAM_RETRIES
from ritmelli.features.queue.ops.retry_test import DROPPED
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_audio_found import audio_found
from ritmelli.features.transition.on_resolved_link_test import LINK
from ritmelli.features.transition.on_resolved_test import FINDING, PLANNING, TWO
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import AudioFound, FindAudio


def test_the_file_of_a_record_prepares_the_next_track_with_its_loudness() -> None:
    queue = QueueState(items=(Entry("q2", "shelf:r2", "Two"),))
    state = State().put(LibraryState(shelf=(TWO,))).put(queue).put(FINDING)
    found = AudioFound(FindAudio("r2", lane="transition.next"), "memory:shelf:r2")
    load = LoadDeck("memory:shelf:r2", 0.0, False, -9.0, "youtube:abcdefghijk")
    prepared = PrepareTransition(load, None, lane="transition.plan")
    assert audio_found(state, found) == Outcome(
        state.put(PLANNING), effects=(prepared,)
    )
    for track, retries, before in (
        (Track(LINK, "Three", 213.0), 0, 213.0 - STREAM_DROPPED),
        (DROPPED, int(STREAM_RETRIES) - 1, 300.0 - STREAM_DROPPED),
        (DROPPED, int(STREAM_RETRIES), None),
    ):
        deck = PlaybackState(track, "playing")
        start = state.put(deck).put(replace(queue, retries=retries))
        plan = replace(prepared, dropped_before=before)
        planning = start.put(PLANNING)
        assert audio_found(start, found) == Outcome(planning, effects=(plan,))
