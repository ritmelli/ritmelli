from dataclasses import replace

from ritmelli.audio.effects import Plan
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.delete_test import ONE, START, TWO
from ritmelli.features.library.ops.analysis_ended import analysis_ended
from ritmelli.features.library.ops.let_go import let_go
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.state import Entry
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Effect
from ritmelli.storage.effects import DeleteAudio, SaveShelf
from ritmelli.testing import run

PLAN = Plan(False, 0, 0, 0, 1, 0, 0, 0, 6, 6, 0, 1, 6, None, None, None, None)


def _delete_audio(transition: TransitionState) -> Effect:
    left = run(START, Delete("r3")).state[LibraryState]
    (deleted,) = let_go(START.put(left).put(transition)).effects
    return deleted


def test_a_record_prepared_on_the_next_deck_waits_for_the_sound() -> None:
    planning = TransitionState(stage="planning", qid="q1")
    armed = TransitionState(coming=PLAN, stage="armed", qid="q1")
    assert _delete_audio(planning) == DeleteAudio("r3", in_use=True)
    assert _delete_audio(armed) == DeleteAudio("r3", in_use=True)


def test_the_record_of_an_armed_transition_waits_and_one_looked_up_does_not() -> None:
    armed = Armed(Entry("q9", "shelf:r3", "Three"), PLAN)
    after = TransitionState(stage="waiting", armed=armed)
    finding = TransitionState(stage="finding", qid="q1")
    assert _delete_audio(after) == DeleteAudio("r3", in_use=True)
    assert _delete_audio(finding) == DeleteAudio("r3", False, lane="library.removed:r3")


def test_the_file_of_the_record_the_analysis_reads_waits_for_its_end() -> None:
    analyzing = START.put(replace(START[LibraryState], analyzing="r3"))
    left = run(analyzing, Delete("r3"))
    assert left.effects[1] == SaveShelf((ONE, TWO))
    assert let_go(left.state).effects == analysis_ended(left.state, "r3").effects == ()
