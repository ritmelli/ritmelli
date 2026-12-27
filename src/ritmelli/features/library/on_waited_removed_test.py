from dataclasses import replace

from ritmelli.features.library.delete_test import AT, ONE, THREE, TWO, held
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.ops.tuning import RETRY
from ritmelli.features.library.state import Download, LibraryState, Removed
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.kernel import Effect, Outcome, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.storage.effects import DeleteAudio, SaveShelf

OTHER = Removed(TWO, ("r1",))
HELD = LibraryState(shelf=(THREE,), analyzing="r3", removed=(Removed(ONE, ()), OTHER))
ENDED = Waited(held("r1"), AT)


def _goes(record: str, in_use: bool) -> tuple[Effect, ...]:
    return SaveShelf((THREE,), waiting=(record,)), DeleteAudio(record, in_use)


def test_the_file_goes_at_the_end_and_the_other_deleted_record_still_waits() -> None:
    start = State().put(HELD).put(PlaybackState(Track("shelf:r2", "Two"), "playing"))
    left = start.put(replace(HELD, removed=(OTHER,)))
    assert waited(start, ENDED) == Outcome(left, effects=_goes("r1", False))
    assert waited(left, Waited(held("r2"), AT)) == Outcome(
        left.put(replace(HELD, removed=())), effects=_goes("r2", True)
    )


def test_a_download_that_runs_holds_the_file_it_may_have_found() -> None:
    link = "youtube:https://youtu.be/aaaaaaaaaaa"
    running = Download(link, "download", "One", "running", 0.0, None, None, False, 0.0)
    start = State().put(replace(HELD, downloads=(running,)))
    assert waited(start, ENDED) == Outcome(start, effects=(held("r1"),))
    done = start.put(replace(HELD, downloads=(replace(running, status="done"),)))
    assert waited(done, ENDED).effects == _goes("r1", False)


def test_the_listen_of_a_deleted_record_on_the_deck_waits_for_it_to_come_back() -> None:
    start = State().put(PlaybackState(Track("shelf:r2", "Two"), "playing"))
    start = start.put(replace(HELD, listen_ref="shelf:r2"))
    again, lap = (Wait(s, lane="library.listen") for s in (RETRY, 10.0))
    assert waited(start, Waited(again, AT)) == Outcome(start, effects=(again,))
    gone = start.put(replace(start[LibraryState], removed=()))
    assert waited(gone, Waited(again, AT)) == Outcome(gone)
    back = start.put(replace(start[LibraryState], shelf=(TWO,)))
    assert waited(back, Waited(again, AT)).effects[-1] == lap


def test_a_record_saved_again_or_put_back_keeps_its_file() -> None:
    again = State().put(replace(HELD, shelf=(ONE,)))
    let_go = again.put(replace(HELD, shelf=(ONE,), removed=(OTHER,)))
    assert waited(again, ENDED) == Outcome(let_go)
    assert waited(let_go, ENDED) == Outcome(let_go)
