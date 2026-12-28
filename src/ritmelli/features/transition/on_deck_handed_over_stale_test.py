from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_deck_changed_test import ARMED, PLAN
from ritmelli.features.transition.on_deck_handed_over import deck_handed_over
from ritmelli.features.transition.on_deck_handed_over_test import (
    HANDED,
    ONE,
    SIMILAR,
    THREE,
    TWO,
)
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.state import Armed, NextChanged
from ritmelli.kernel import Outcome, State

PLAYING = State().put(PlaybackState(ONE, "playing"))


def test_a_handover_of_another_arm_changes_nothing() -> None:
    state = PLAYING.put(replace(ARMED, qid="q3", armed=Armed(THREE, PLAN)))
    assert deck_handed_over(state, HANDED) == Outcome(state)


def test_an_armed_entry_asked_for_stays_when_dropped_and_leaves_on_air() -> None:
    queue = QueueState(items=(TWO, THREE))
    armed = replace(ARMED, armed=Armed(replace(TWO, similar=True), PLAN))
    dropped = next_changed(PLAYING.put(queue).put(armed), NextChanged(swapped=True))
    assert dropped.effects[0] == DropTransition()
    assert dropped.state[QueueState] == queue
    late = next_changed(dropped.state, NextChanged(swapped=True))
    assert late == Outcome(dropped.state)
    handed = deck_handed_over(dropped.state, HANDED).state
    assert handed[QueueState].items == (THREE,)
    video = TWO.ref.removeprefix("youtube:")
    assert handed[PlaybackState].track == Track(TWO.ref, "Two", video=video)
    changed = dropped.state.put(QueueState((replace(SIMILAR, qid=TWO.qid), THREE)))
    started = deck_handed_over(changed, HANDED).state
    clip = Track(TWO.ref, "Two", video=video, similar=True)
    assert started[PlaybackState].track == clip
    assert started[QueueState].items == (THREE,)


def test_a_moved_similar_entry_stays_between_two_chosen_as_the_first_comes_in() -> None:
    moved = replace(SIMILAR, qid="q5", pinned=True)
    queue = QueueState(items=(TWO, moved, THREE, SIMILAR))
    armed = replace(ARMED, armed=Armed(TWO, PLAN))
    handed = deck_handed_over(PLAYING.put(queue).put(armed), HANDED).state
    assert handed[QueueState].items == (moved, THREE)
