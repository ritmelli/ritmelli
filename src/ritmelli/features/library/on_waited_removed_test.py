from dataclasses import replace

from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.ops.undo_over import undo_closed
from ritmelli.features.library.state import Download, LibraryState, Record, Removed
from ritmelli.features.playback.state import PlaybackState, QuickSound, Track
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.storage.effects import DeleteAudio

ID = "video000001"
RECORD = Record(ID, "One", 200.0, ID, None, None, "2000-01-01T00:00:00")
OTHER = Removed(replace(RECORD, id="video000002"), ())
LIBRARY = LibraryState(removed=(Removed(RECORD, ("r1",)), OTHER))
WAIT = Wait(60.0, lane=f"library.removed:{ID}")
OVER = Waited(WAIT, "2026-01-01T00:00:00+00:00")
SAME = Download(f"youtube:{ID}", "", "x", "running", 0.5, None, None, False, 0.0)
AT_RELEASE = DeleteAudio(ID, in_use=True)


def test_the_file_goes_with_the_undo_or_when_the_sound_lets_go_of_it() -> None:
    free = replace(LIBRARY, downloads=(replace(SAME, status="done"),))
    deck = PlaybackState(Track(f"shelf:{ID}", "One"), "paused")
    on_top = PlaybackState(on_top=(QuickSound(f"shelf:{ID}", "One", 0),))
    now = (AT_RELEASE, DeleteAudio(ID, in_use=False))
    cases = ((PlaybackState(), now), (deck, now[:1]), (on_top, now[:1]))
    for sound, effects in cases:
        start = State().put(sound)
        left = start.put(replace(free, removed=(OTHER,)))
        assert waited(start.put(free), OVER) == Outcome(left, effects=effects)


def test_a_measure_or_a_download_keeps_the_file_once_more_with_no_undo() -> None:
    waits = (OTHER, Removed(RECORD, (ID,)))
    for busy in (
        replace(LIBRARY, analyzing=ID),
        replace(LIBRARY, downloads=(replace(SAME, id="youtube:video000003"),)),
    ):
        after = State().put(replace(busy, removed=waits))
        assert waited(State().put(busy), OVER) == Outcome(after, effects=(WAIT,))


def test_a_record_saved_again_or_put_back_keeps_its_file() -> None:
    again = State().put(replace(LIBRARY, shelf=(RECORD,)))
    left = again.put(LibraryState((RECORD,), removed=(OTHER,)))
    assert waited(again, OVER) == waited(left, OVER) == Outcome(left)


def test_as_the_app_closes_each_file_goes_but_the_one_that_downloads_again() -> None:
    start = State().put(replace(LIBRARY, downloads=(SAME,)))
    other = OTHER.record.id
    now = (DeleteAudio(other, in_use=True), DeleteAudio(other, in_use=False))
    left = State().put(LibraryState(downloads=(SAME,)))
    assert undo_closed(start) == (left, now)
    assert undo_closed(State()) == (State(), ())
