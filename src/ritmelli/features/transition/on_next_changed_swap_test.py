from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_next_changed_test import ASKED, WAIT
from ritmelli.features.transition.on_resolve_failed_again_test import CHOSEN
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.on_waited_burst_test import CHANGED, WAITED, finish
from ritmelli.features.transition.on_waited_test import ENDED, PLAYING
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved

ALBUM = "youtube:album000001"
SWAPPED = State().put(QueueState(items=(Entry("q3", ALBUM, "Song"),)))
CLIP_LOOKUP = Resolve("youtube:clip0000001", lane="transition.next")
LOOKUP = Resolve(ALBUM, lane="transition.next")
FINDING = TransitionState(stage="finding", qid="q3")


def test_the_album_track_is_looked_up_and_the_clip_stream_prepares_nothing() -> None:
    state = SWAPPED.put(FINDING)
    assert resolved(state, Resolved(CLIP_LOOKUP, "memory:clip")) == Outcome(state)
    assert next_changed(state, NextChanged(swapped=True)) == Outcome(
        state.put(ASKED), effects=(LOOKUP, WAIT)
    )
    due = PLAYING.put(QueueState(items=(replace(CHOSEN, ref=ALBUM),)))
    ended = waited(due, ENDED)
    changed = next_changed(ended.state, NextChanged(swapped=True))
    assert (*ended.effects, *changed.effects) == (LOOKUP, WAIT)


def test_a_transition_armed_for_the_clip_is_dropped_for_the_album_track() -> None:
    state = SWAPPED.put(TransitionState(coming=PLAN, stage="armed", qid="q3"))
    assert next_changed(state, NextChanged(swapped=True)) == Outcome(
        state.put(ASKED), effects=(DropTransition(), LOOKUP, WAIT)
    )


def test_the_album_track_of_the_first_entry_counts_as_a_change_of_the_burst() -> None:
    for before in (ASKED, CHANGED):
        state = PLAYING.put(SWAPPED[QueueState]).put(before)
        old = waited(state, WAITED)
        assert not old.effects and old.state == state
        swap = next_changed(old.state, NextChanged(swapped=True))
        assert swap == Outcome(state.put(CHANGED), (WAIT,))
        assert finish(swap.state).effects == (LOOKUP,)
