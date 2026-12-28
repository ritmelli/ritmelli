from dataclasses import replace

from ritmelli.audio.effects import ArmTransition, DropTransition, TransitionMissed
from ritmelli.features.autoplay.ops.swap_test import VIDEO, album_change
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition import on_transition_planned_test as plan
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_resolve_failed_again_test import CHOSEN, ON_AIR
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_transition_missed import transition_missed
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.on_waited_test import ENDED, PLAYING
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved

ALBUM = "youtube:album000001"
SWAPPED = State().put(QueueState(items=(Entry("q3", ALBUM, "Song"),)))
CLIP_LOOKUP = Resolve("youtube:clip0000001", lane="transition.next")
LOOKUP = Resolve(ALBUM, lane="transition.next")
SIMILAR = replace(LOOKUP, similar=True, on_air="mock:one")
FINDING = TransitionState(stage="finding", qid="q3")


def test_the_album_track_is_looked_up_and_the_clip_stream_prepares_nothing() -> None:
    state = SWAPPED.put(FINDING)
    assert resolved(state, Resolved(CLIP_LOOKUP, "memory:clip")) == Outcome(state)
    changed, swap = album_change(ON_AIR.put(FINDING))
    assert changed[TransitionState] == TransitionState(stage="due")
    first = next_changed(changed, NextChanged())
    assert first == Outcome(changed.put(FINDING), (SIMILAR,))
    planning = first.state.put(replace(FINDING, stage="planning"))
    armed = plan.transition_planned(planning, plan.PLANNED).state
    assert next_changed(armed, swap) == Outcome(armed)
    due = PLAYING.put(QueueState(items=(replace(CHOSEN, ref=ALBUM),)))
    ended = waited(due, ENDED)
    changed = next_changed(ended.state, NextChanged(swapped=True))
    assert (*ended.effects, *changed.effects) == (LOOKUP,)


def test_the_clip_plan_cannot_arm_the_album_even_before_the_swap_arrives() -> None:
    planning = replace(FINDING, stage="planning")
    armed = replace(FINDING, stage="armed", coming=PLAN, armed=Armed(VIDEO, PLAN))
    state, swap = album_change(ON_AIR.put(planning))
    late = plan.transition_planned(state, plan.PLANNED)
    due = state.put(TransitionState(stage="due"))
    assert late == Outcome(due, plan.DROPPED)
    assert next_changed(due, swap) == Outcome(state.put(FINDING), (SIMILAR,))
    for mix in (planning, armed):
        state, swap = album_change(ON_AIR.put(mix))
        renewed = state.put(replace(FINDING, armed=mix.armed))
        dropped = (DropTransition(), SIMILAR)
        assert next_changed(state, swap) == Outcome(renewed, dropped)
        assert next_changed(renewed, swap) == Outcome(renewed)
        if mix.armed:
            missed = TransitionMissed(ArmTransition(VIDEO.qid))
            assert transition_missed(state, missed) == Outcome(due)
            assert transition_missed(renewed, missed) == Outcome(state.put(FINDING))
