from dataclasses import replace

from ritmelli.audio.effects import DropTransition, MarkDeck
from ritmelli.features.autoplay.state import AutoplayState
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
from ritmelli.features.transition.on_transition_ended import transition_ended
from ritmelli.features.transition.on_transition_ended_test import ENDED
from ritmelli.features.transition.state import Armed, NextChanged
from ritmelli.kernel import Outcome, State

PLAYING = State().put(PlaybackState(ONE, "playing"))


def test_a_handover_of_another_arm_changes_nothing() -> None:
    state = PLAYING.put(replace(ARMED, qid="q3", armed=Armed(THREE, PLAN)))
    assert deck_handed_over(state, HANDED) == Outcome(state)


def test_an_armed_entry_asked_for_stays_when_dropped_and_leaves_on_air() -> None:
    pasted = replace(TWO, title="https://youtu.be/bbbbbbbbbbb")
    queue = QueueState(items=(pasted, THREE, SIMILAR))
    old = replace(TWO, duration=200.0, channel="Channel", similar=True)
    armed = replace(ARMED, armed=Armed(old, PLAN))
    start = PLAYING.put(queue).put(armed).put(AutoplayState(found_of=ONE.ref))
    dropped = next_changed(start, NextChanged(swapped=True))
    assert dropped.effects[0] == DropTransition()
    assert dropped.state[QueueState] == queue
    handed = deck_handed_over(dropped.state, HANDED).state
    assert handed[QueueState].items == (THREE,)
    assert handed[AutoplayState] == AutoplayState(found_of=TWO.ref, seed_title="Two")
    track = Track(TWO.ref, "Two", 200.0, "Channel", video="bbbbbbbbbbb")
    assert handed[PlaybackState].track == track
    assert transition_ended(handed, ENDED).effects == (
        MarkDeck(20.0, lane="transition.mark"),
    )


def test_the_armed_video_fills_only_missing_details_of_the_same_video() -> None:
    live = "youtube:https://www.youtube.com/live/bbbbbbbbbbb"
    old = replace(TWO, ref=live, video="bbbbbbbbbbb", duration=200.0, similar=True)
    start = PLAYING.put(replace(ARMED, armed=Armed(old, PLAN)))
    for video, duration in (("bbbbbbbbbbb", 200.0), ("ccccccccccc", None)):
        ref = f"youtube:https://www.youtube.com/v/{video}"
        chosen = replace(TWO, ref=ref, title="Chosen", video=video)
        handed = deck_handed_over(start.put(QueueState((chosen,))), HANDED)
        track = Track(ref, "Chosen", duration, video=video)
        assert handed.state[PlaybackState].track == track


def test_a_moved_similar_entry_stays_between_two_chosen_as_the_first_comes_in() -> None:
    moved = replace(SIMILAR, qid="q5", pinned=True)
    queue = QueueState(items=(TWO, moved, THREE, SIMILAR))
    armed = replace(ARMED, armed=Armed(TWO, PLAN))
    handed = deck_handed_over(PLAYING.put(queue).put(armed), HANDED).state
    assert handed[QueueState].items == (moved, THREE)
