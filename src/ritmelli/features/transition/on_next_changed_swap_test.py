from dataclasses import replace

import pytest

from ritmelli.audio.effects import DropTransition
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import ONE, PLAN
from ritmelli.features.transition.on_deck_handed_over_test import TWO as VIDEO
from ritmelli.features.transition.on_deck_marked_test import SAVED, WAITING
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_next_changed_test import NOW_FIRST, TWO
from ritmelli.features.transition.on_resolve_failed_again_test import CHOSEN
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.on_waited_test import ENDED, PLAYING
from ritmelli.features.transition.ops.quiet import quiet
from ritmelli.features.transition.ops.upcoming import upcoming
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.features.transition.upcoming_test import EARLY, FIRST, SIMILAR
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
    due = SWAPPED.put(TransitionState(stage="due"))
    assert next_changed(due, NextChanged()) == Outcome(
        state.put(replace(FINDING, burst="asked")), effects=(LOOKUP, quiet())
    )
    due = PLAYING.put(QueueState(items=(replace(CHOSEN, ref=ALBUM),)))
    ended = waited(due, ENDED)
    changed = next_changed(ended.state, NextChanged())
    assert (*ended.effects, *changed.effects) == (LOOKUP, quiet())


def test_a_change_in_the_wait_drops_the_plan_of_a_song_no_longer_first() -> None:
    armed = TransitionState(PLAN, None, "armed", "q2", Armed(TWO, PLAN), "asked")
    due = TransitionState(stage="due", armed=armed.armed)
    first = NOW_FIRST.put(QueueState(items=(TWO,)))
    for start, left, drop in (
        (NOW_FIRST, due, (DropTransition(),)),
        (first, armed, ()),
    ):
        state = start.put(armed)
        assert next_changed(state, NextChanged()) == Outcome(
            state.put(replace(left, burst="changed")), effects=(*drop, quiet())
        )


@pytest.mark.parametrize("similar", [False, True])
def test_a_saved_song_that_comes_first_is_looked_up_in_its_file(similar: bool) -> None:
    queue = QueueState(items=(replace(VIDEO, similar=similar),))
    state = SAVED.put(PlaybackState(ONE, "playing")).put(queue)
    found = (FindAudio("r2", lane="transition.next"), quiet())
    for stage in ("due", "finding", "planning", "armed"):
        looking = TransitionState(stage=stage, qid="q3")
        drop = (DropTransition(),) if stage in ("planning", "armed") else ()
        asked = next_changed(state.put(looking), NextChanged()).effects
        assert asked == (*drop, *found)


def test_a_change_in_the_wait_before_the_mark_only_starts_the_wait_again() -> None:
    for burst in ("asked", "changed"):
        for items in ((SIMILAR, TWO), (TWO, SIMILAR), ()):
            waiting = PLAYING.put(QueueState(items=items))
            state = waiting.put(replace(WAITING, burst=burst))
            changed = waiting.put(replace(WAITING, burst="changed"))
            assert next_changed(state, NextChanged()) == Outcome(
                changed, effects=(quiet(),)
            )

    waiting = PLAYING.put(FIRST[QueueState])
    for burst in ("asked", "changed"):
        assert upcoming(waiting.put(replace(WAITING, burst=burst))) == (EARLY,)
