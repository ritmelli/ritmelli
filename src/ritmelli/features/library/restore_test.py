from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.restore import Restore
from ritmelli.features.library.state import LibraryState, Record, Removed, Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.storage.effects import SaveShelf
from ritmelli.testing import run

ADDED = "2000-01-01T00:00:00"
A, B, C, D = (Record(name, name, 200.0, name, None, None, ADDED) for name in "abcd")
MINE = replace(A, title="Mine", last_position=42.0, plays=3, quick=True, icon="bell")
SHELF = (MINE, replace(B, tempo=Tempo(98.0, 100.0)), C, D)


def test_records_go_back_whole_to_their_places_in_another_order() -> None:
    left = run(State().put(LibraryState(SHELF)), Delete("b")).state
    left = run(run(left, Delete("a")).state, Delete("d")).state
    back = run(run(left, Restore("b")).state, Restore("a")).state
    assert back[LibraryState].shelf == SHELF[:3]
    done = run(back, Restore("d"))
    assert done.effects == (SaveShelf(SHELF, ended=("youtube:d",)),)
    assert done.state[LibraryState] == LibraryState(SHELF)


def test_a_record_saved_again_gives_way_to_the_one_of_before() -> None:
    tempo = Tempo(120.0, 121.0)
    library = LibraryState((C, A), removed=(Removed(B, ("a",)), Removed(MINE, ())))
    start = State().put(library).put(PlaybackState(Track("shelf:a", "a"), "playing"))
    start = start.put(AutoplayState(analyzed=(VideoTempo("youtube:a", tempo),)))
    done = run(start, Restore("a")).state
    back = LibraryState((replace(MINE, tempo=tempo), C), removed=library.removed[:1])
    assert done[LibraryState] == back
    assert done[PlaybackState].track == Track("shelf:a", "Mine")
    again = run(start, Delete("a")).state[LibraryState].removed
    assert again == (library.removed[0], Removed(A, ("c",)))
    assert run(start, Restore("b")).state[LibraryState].shelf == (B, C, A)
    assert run(done, Restore("a")) == Outcome(done)


def test_past_its_time_a_record_does_not_come_back() -> None:
    late = Rejected("restore.too_late")
    waits = State().put(LibraryState((B,), removed=(Removed(A, ("a",)),)))
    assert run(waits, Restore("a")) == Outcome(waits, rejected=late)
    assert run(waits, Restore("c")) == Outcome(waits, rejected=late)
