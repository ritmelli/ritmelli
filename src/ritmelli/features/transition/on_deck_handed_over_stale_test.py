from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_deck_changed_test import ARMED, PLAN
from ritmelli.features.transition.on_deck_handed_over import deck_handed_over
from ritmelli.features.transition.on_deck_handed_over_test import (
    HANDED,
    ONE,
    THREE,
    TWO,
)
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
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
    handed = deck_handed_over(dropped.state, HANDED).state
    overlap = TransitionState(done=PLAN, stage="overlap", armed=armed.armed)
    assert handed[TransitionState] == overlap
    assert handed[QueueState].items == (THREE,)
    video = TWO.ref.removeprefix("youtube:")
    assert handed[PlaybackState].track == Track(TWO.ref, "Two", video=video)
