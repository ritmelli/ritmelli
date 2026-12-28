from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.autoplay.ops.swap_test import HEAD, SAVED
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
    handed = deck_handed_over(dropped.state, HANDED).state
    assert handed[QueueState].items == (THREE,)
    video = TWO.ref.removeprefix("youtube:")
    assert handed[PlaybackState].track == Track(TWO.ref, "Two", video=video)


def test_a_clip_on_air_stays_a_clip_when_its_album_track_took_its_entry() -> None:
    entry = replace(HEAD, qid=TWO.qid)
    armed = replace(ARMED, armed=Armed(entry, PLAN))
    queue = QueueState((replace(TWO, similar=True), THREE))
    start = SAVED.put(PLAYING[PlaybackState]).put(queue).put(armed)
    handed = deck_handed_over(start, HANDED).state
    playing = Track(entry.ref, "Clip", 200.0, video=entry.video, similar=True)
    assert handed[PlaybackState].track == playing
    assert handed[QueueState].items == (THREE,)


def test_a_moved_similar_entry_stays_between_two_chosen_as_the_first_comes_in() -> None:
    moved = replace(SIMILAR, qid="q5", pinned=True)
    queue = QueueState(items=(TWO, moved, THREE, SIMILAR))
    armed = replace(ARMED, armed=Armed(TWO, PLAN))
    handed = deck_handed_over(PLAYING.put(queue).put(armed), HANDED).state
    assert handed[QueueState].items == (moved, THREE)
