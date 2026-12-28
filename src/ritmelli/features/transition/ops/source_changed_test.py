from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.queue.ops.next_changed import next_changed as front_changed
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import ARMED, PLAN
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_resolved_test import FINDING, PLANNING
from ritmelli.features.transition.ops.source_changed import source_changed
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import AudioMissing, FindAudio

MISSING = AudioMissing(FindAudio("r2", lane="transition.next"))


def preparing(video: Entry) -> tuple[TransitionState, ...]:
    return FINDING, PLANNING, replace(ARMED, armed=Armed(video, PLAN))


def test_a_change_to_another_entry_or_the_same_source_keeps_the_lookup() -> None:
    active = State().put(FINDING)
    clip = Entry("q2", "mock:two", "Two")
    assert source_changed(active, clip, clip.ref) == active
    assert source_changed(active, replace(clip, qid="q3"), "shelf:r2") == active


def reversed_queue(state: State) -> State:
    queue = state[QueueState]
    return state.put(replace(queue, items=queue.items[::-1]))


def returned(before: State, chosen: State, /) -> None:
    [away] = front_changed(before, reversed_queue(before))
    first = reversed_queue(chosen)
    [back] = front_changed(chosen, first)
    mix = before[TransitionState]
    drop = () if mix == FINDING else (DropTransition(),)
    finding = replace(FINDING, armed=mix.armed)
    renewed = next_changed(first, away)
    assert renewed == Outcome(first.put(finding), (*drop, MISSING.of))
    assert next_changed(renewed.state, back) == Outcome(renewed.state)
