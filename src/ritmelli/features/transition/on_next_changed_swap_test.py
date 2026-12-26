from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_next_changed_test import FINDING, WAIT
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.on_waited_test import WAITED
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.features.transition.upcoming_test import EARLY, LONGER, WAITING
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved

ALBUM = "youtube:album000001"
SWAPPED = State().put(QueueState(items=(Entry("q3", ALBUM, "Song"),)))
CLIP_LOOKUP = Resolve("youtube:clip0000001", lane="transition.next")
LOOKUP = Resolve(ALBUM, lane="transition.next")


def test_the_album_track_is_looked_up_and_the_clip_stream_prepares_nothing() -> None:
    state = SWAPPED.put(replace(FINDING, burst=None))
    clip = Resolved(CLIP_LOOKUP, "memory:clip")
    for each in (state, state.put(replace(FINDING, burst="changed"))):
        assert resolved(each, clip) == Outcome(each)
    assert next_changed(state, NextChanged(swapped=True)) == Outcome(
        state.put(FINDING), effects=(LOOKUP, WAIT)
    )


def test_a_transition_armed_for_the_clip_is_dropped_for_the_album_track() -> None:
    state = SWAPPED.put(TransitionState(coming=PLAN, stage="armed", qid="q3"))
    assert next_changed(state, NextChanged(swapped=True)) == Outcome(
        state.put(FINDING), effects=(DropTransition(), LOOKUP, WAIT)
    )


def test_the_album_track_of_the_first_entry_counts_as_a_change_of_the_burst() -> None:
    swap = NextChanged(swapped=True)
    changed = SWAPPED.put(replace(FINDING, burst="changed"))
    for state in (SWAPPED.put(FINDING), changed):
        assert next_changed(state, NextChanged()) == Outcome(state)
        assert next_changed(state, swap) == Outcome(changed, (WAIT,))
    waiting = LONGER.put(WAITING)
    asked = waiting.put(replace(WAITING, burst="asked"))
    assert next_changed(waiting, swap) == Outcome(asked, (EARLY, WAIT))
    later = waiting.put(replace(WAITING, burst="changed"))
    assert waited(later, WAITED) == Outcome(waiting, (EARLY,))
