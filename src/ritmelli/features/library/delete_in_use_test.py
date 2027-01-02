from ritmelli.audio.effects import Plan
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.delete_test import ONE, START, THREE, TWO
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.ops.undo_over import undo_wait
from ritmelli.features.library.state import LibraryState, Removed
from ritmelli.features.queue.state import Entry
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Effect
from ritmelli.ports.clock.effects import Waited
from ritmelli.storage.effects import DeleteAudio, SaveShelf
from ritmelli.testing import run

PLAN = Plan(False, 0, 0, 0, 1, 0, 0, 0, 6, 6, 0, 1, 6, None, None, None, None)


def _delete_audio(transition: TransitionState) -> Effect:
    start = START.put(LibraryState(removed=(Removed(THREE, ()),)))
    return waited(start.put(transition), Waited(undo_wait("r3"), "")).effects[-1]


def test_the_record_of_an_armed_transition_waits_and_another_does_not() -> None:
    armed = Armed(Entry("q9", "shelf:r3", "Three"), PLAN)
    after = TransitionState(stage="waiting", armed=armed)
    other = TransitionState(armed=Armed(Entry("q1", "shelf:r1", "One"), PLAN))
    assert _delete_audio(after) == DeleteAudio("r3", in_use=True)
    assert _delete_audio(other) == DeleteAudio("r3", in_use=False)


def test_a_record_deleted_as_the_app_closes_has_no_undo() -> None:
    late = run(START.put(WindowState(closing=True)), Delete("r3"))
    goes = (DeleteAudio("r3", in_use=True), DeleteAudio("r3", in_use=False))
    assert late.effects == (SaveShelf((ONE, TWO)), *goes)
    assert late.state[LibraryState] == LibraryState(shelf=(ONE, TWO))
