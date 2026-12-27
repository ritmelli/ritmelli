from dataclasses import replace

from ritmelli.features.library.delete_test import AT, ONE, THREE, TWO, held
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.restore import Restore
from ritmelli.features.library.state import Download, LibraryState, Removed
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.ports.clock.effects import Waited
from ritmelli.storage.effects import DeleteAudio

OTHER = Removed(TWO, ("r1",))
HELD = LibraryState(shelf=(THREE,), analyzing="r3", removed=(Removed(ONE, ()), OTHER))
ENDED = Waited(held("r1"), AT)


def test_the_file_goes_at_the_end_and_the_other_deleted_record_still_waits() -> None:
    start = State().put(HELD).put(PlaybackState(Track("shelf:r2", "Two"), "playing"))
    left = start.put(replace(HELD, removed=(OTHER,)))
    assert waited(start, ENDED) == Outcome(left, effects=(DeleteAudio("r1", False),))
    end = Waited(held("r2"), AT)
    busy = waited(left, end)
    assert busy.effects == (end.of,)
    idle = busy.state.put(PlaybackState())
    assert waited(idle, end).effects == (DeleteAudio("r2", False),)


def test_a_download_that_runs_holds_the_file_it_may_have_found() -> None:
    link = "youtube:https://youtu.be/aaaaaaaaaaa"
    running = Download(link, "download", "One", "running", 0.0, None, None, False, 0.0)
    start = State().put(replace(HELD, downloads=(running,)))
    busy = waited(start, ENDED)
    assert busy.effects == (ENDED.of,)
    assert Restore("r1").apply(busy.state).rejected == Rejected("restore.too_late")
    finished = replace(running, status="done")
    done = start.put(replace(busy.state[LibraryState], downloads=(finished,)))
    assert waited(done, ENDED).effects == (DeleteAudio("r1", False),)


def test_a_record_saved_again_or_put_back_keeps_its_file() -> None:
    again = State().put(replace(HELD, shelf=(ONE,)))
    left = again.put(replace(HELD, shelf=(ONE,), removed=(OTHER,)))
    assert waited(again, ENDED) == Outcome(left)
    assert waited(left, ENDED) == Outcome(left)
