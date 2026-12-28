from dataclasses import replace

from ritmelli.audio.effects import Plan
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.delete_test import ONE, START, TWO
from ritmelli.features.library.on_audio_found import audio_found
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.ops.analysis_ended import analysis_ended
from ritmelli.features.library.ops.let_go import let_go
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.state import Entry
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Effect
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.storage.effects import AudioFound, DeleteAudio, FindAudio, SaveShelf
from ritmelli.testing import run

PLAN = Plan(False, 0, 0, 0, 1, 0, 0, 0, 6, 6, 0, 1, 6, None, None, None, None)


def _delete_audio(transition: TransitionState) -> Effect:
    left = run(START.put(transition), Delete("r3")).state
    (deleted,) = let_go(left).effects
    return deleted


def test_the_record_of_an_armed_transition_waits_and_one_looked_up_does_not() -> None:
    armed = Armed(Entry("q9", "shelf:r3", "Three"), PLAN)
    after = TransitionState(stage="waiting", armed=armed)
    finding = TransitionState(stage="finding", qid="q1")
    assert _delete_audio(after) == DeleteAudio("r3", True, lane="library.removed:r3")
    assert _delete_audio(finding) == DeleteAudio("r3", False, lane="library.removed:r3")


def test_an_early_end_of_analysis_keeps_the_file_until_undo_expires() -> None:
    analyzing = START.put(replace(START[LibraryState], analyzing="r3"))
    left = run(analyzing, Delete("r3"))
    find, saved, timer = left.effects
    assert saved == SaveShelf((ONE, TWO))
    assert isinstance(find, FindAudio) and isinstance(timer, Wait)
    known = audio_found(left.state, AudioFound(find, "library/r3.webm")).state
    ended = analysis_ended(known, "r3")
    assert let_go(known).effects == ended.effects == ()

    def by(second: float) -> tuple[Effect, ...]:
        if timer.seconds > second:
            return ended.effects
        return waited(ended.state, Waited(timer, "now")).effects

    assert by(59) == ()
    assert by(60)[0] == DeleteAudio("r3", False, lane=timer.lane)
