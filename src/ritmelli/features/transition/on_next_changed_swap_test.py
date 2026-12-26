from dataclasses import replace

import pytest

from ritmelli.audio.effects import DropTransition
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import ONE, PLAN
from ritmelli.features.transition.on_deck_handed_over_test import TWO
from ritmelli.features.transition.on_deck_marked_test import SAVED
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.storage.effects import FindAudio

ALBUM = "youtube:album000001"
SWAPPED = State().put(QueueState(items=(Entry("q3", ALBUM, "Song"),)))
CLIP_LOOKUP = Resolve("youtube:clip0000001", lane="transition.next")
LOOKUP = Resolve(ALBUM, lane="transition.next")
FINDING = TransitionState(stage="finding", qid="q3")


def test_the_album_track_is_looked_up_and_the_clip_stream_prepares_nothing() -> None:
    state = SWAPPED.put(FINDING)
    assert resolved(state, Resolved(CLIP_LOOKUP, "memory:clip")) == Outcome(state)
    assert next_changed(state, NextChanged(swapped=True)) == Outcome(
        state, effects=(LOOKUP,)
    )


def test_a_transition_armed_for_the_clip_is_dropped_for_the_album_track() -> None:
    state = SWAPPED.put(TransitionState(coming=PLAN, stage="armed", qid="q3"))
    assert next_changed(state, NextChanged(swapped=True)) == Outcome(
        state.put(FINDING), effects=(DropTransition(), LOOKUP)
    )


@pytest.mark.parametrize("similar", [False, True])
def test_a_saved_song_that_comes_first_is_looked_up_in_its_file(similar: bool) -> None:
    queue = QueueState(items=(replace(TWO, similar=similar),))
    state = SAVED.put(PlaybackState(ONE, "playing")).put(queue)
    found = (FindAudio("r2", lane="transition.next"),)
    for stage in ("due", "finding"):
        looking = TransitionState(stage=stage, qid="q3")
        assert next_changed(state.put(looking), NextChanged()).effects == found
    for stage in ("planning", "armed"):
        ready = TransitionState(stage=stage, qid="q3")
        dropped = next_changed(state.put(ready), NextChanged()).effects
        assert dropped == (DropTransition(), *found)
