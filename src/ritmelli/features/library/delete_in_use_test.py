from dataclasses import replace

from ritmelli.audio.effects import Plan
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.delete_test import ONE, START, THREE, TWO
from ritmelli.features.library.on_analysis_failed import analysis_failed
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.ops.analysis_ended import analysis_ended
from ritmelli.features.library.state import LibraryState, Removed
from ritmelli.features.queue.state import Entry
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Effect
from ritmelli.ports.analysis.effects import AnalysisFailed, AnalyzeTrack
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.storage.effects import DeleteAudio, FindAudio, SaveShelf
from ritmelli.testing import run

PLAN = Plan(False, 0, 0, 0, 1, 0, 0, 0, 6, 6, 0, 1, 6, None, None, None, None)


def _delete_audio(transition: TransitionState) -> Effect:
    return run(START.put(transition), Delete("r3")).effects[-1]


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
    assert _delete_audio(finding) == DeleteAudio("r3", in_use=False)


def test_the_file_of_the_record_the_analysis_reads_waits_for_its_end() -> None:
    analyzing = START.put(replace(START[LibraryState], analyzing="r3"))
    deleted = run(analyzing, Delete("r3"))
    assert deleted.effects == (
        SaveShelf((ONE, TWO)),
        DeleteAudio("r3", in_use=False, analyzing=True),
    )
    waiting = deleted.state[LibraryState]
    assert waiting.removed == (Removed(THREE, ()),)
    new = replace(THREE, title="New")
    back = deleted.state.put(replace(waiting, shelf=(ONE, TWO, new)))
    again = run(back, Delete("r3"))
    assert again.effects == deleted.effects
    assert again.state == deleted.state
    ended = analysis_ended(back, "r3")
    assert ended.effects == (DeleteAudio("r3", in_use=False),)
    assert not ended.state[LibraryState].removed

    job = AnalyzeTrack("r3", "a.webm", lane="library.analyze")
    failed = analysis_failed(back, AnalysisFailed(job, "the analysis passed 180 s"))
    pause = Wait(1.0, lane="library.analyze")
    assert failed.effects == (pause,)
    retry = waited(failed.state, Waited(pause, "later"))
    assert retry.effects == (*ended.effects, FindAudio("r3", lane="library.analyze"))
    assert not retry.state[LibraryState].removed
