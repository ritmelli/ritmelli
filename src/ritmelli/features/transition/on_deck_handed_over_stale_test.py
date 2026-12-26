from dataclasses import replace

from ritmelli.audio.effects import ArmTransition, DeckHandedOver, DropTransition
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_deck_handed_over import deck_handed_over
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.kernel import Outcome, State

THREE = Entry("q3", "mock:three", "Three")


def _armed(entry: Entry) -> State:
    armed = TransitionState(
        coming=PLAN, stage="armed", qid="q3", armed=Armed(entry, PLAN)
    )
    return State().put(PlaybackState(Track("mock:one", "One"), "playing")).put(armed)


def test_a_handover_of_another_arm_changes_nothing() -> None:
    state = _armed(THREE)
    handed = DeckHandedOver(ArmTransition("q2"), 9, 0.5, 235.0)
    assert deck_handed_over(state, handed) == Outcome(state)


def test_an_armed_entry_someone_asked_for_stays_when_dropped_and_leaves_on_air() -> (
    None
):
    queue = QueueState(items=(THREE, Entry("q4", "mock:four", "Four")))
    start = _armed(replace(THREE, similar=True)).put(queue)
    dropped = next_changed(start, NextChanged(swapped=True))
    assert dropped.effects[0] == DropTransition()
    assert dropped.state[QueueState] == queue
    late = DeckHandedOver(ArmTransition("q3"), 9, 0.5, 235.0)
    handed = deck_handed_over(dropped.state, late).state
    assert handed[QueueState].items == queue.items[1:]
    assert handed[PlaybackState].track == Track("mock:three", "Three")
