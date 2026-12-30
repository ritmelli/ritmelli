from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.ops.forget_swapped import forget_swapped
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Outcome, State

ONE = Entry("q1", "mock:one", "One")
CLIP = Entry("q2", "mock:clip", "Clip", similar=True)
FINDING = TransitionState(stage="finding", qid="q2", burst="changed")
PLANNING = replace(FINDING, stage="planning")
ARMED = TransitionState(PLAN, None, "armed", "q2", Armed(CLIP, PLAN), "changed")


def test_what_was_prepared_for_a_swapped_entry_is_forgotten_wherever_it_is() -> None:
    album, chosen = replace(CLIP, ref="mock:album"), replace(CLIP, similar=False)
    due = TransitionState(stage="due", burst="changed")
    for transition, left, drop in (
        (FINDING, due, ()),
        (PLANNING, due, (DropTransition(),)),
        (ARMED, replace(due, armed=ARMED.armed), (DropTransition(),)),
    ):
        before = State().put(QueueState(items=(ONE, CLIP))).put(transition)
        for items in ((ONE, album), (chosen, ONE)):
            after = before.put(QueueState(items=items))
            assert forget_swapped(before, after) == Outcome(
                after.put(left), effects=drop
            )
        moved = before.put(QueueState(items=(CLIP, replace(ONE, ref=album.ref))))
        assert forget_swapped(before, moved) == Outcome(moved)
