from dataclasses import replace

from ritmelli.features.library.on_download_asked import download_asked
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.state import DownloadAsked, LibraryState, Record, Removed
from ritmelli.features.playback.state import PlaybackState, QuickSound, Track
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage.effects import DeleteAudio, SaveShelf

ID = "video000001"
RECORD = Record(ID, "One", 200.0, ID, None, None, "2000-01-01T00:00:00")
OTHER = Removed(replace(RECORD, id="video000002"), ())
LIBRARY = LibraryState(removed=(Removed(RECORD, ("r1",)), OTHER))
WAIT = Wait(60.0, lane=f"library.removed:{ID}")
OVER = Waited(WAIT, "2026-01-01T00:00:00+00:00")
GOES = (DeleteAudio(ID, in_use=True), DeleteAudio(ID, in_use=False))
AGAIN = (Removed(RECORD, ("r1", ID)), OTHER)


def test_the_file_goes_with_the_undo_or_when_the_sound_lets_go_of_it() -> None:
    deck = PlaybackState(Track(f"shelf:{ID}", "One"), "paused")
    on_top = PlaybackState(on_top=(QuickSound(f"shelf:{ID}", "One", 0),))
    cases = ((PlaybackState(), GOES), (deck, GOES[:1]), (on_top, GOES[:1]))
    for sound, effects in cases:
        start = State().put(sound)
        left = start.put(replace(LIBRARY, removed=(OTHER,)))
        assert waited(start.put(LIBRARY), OVER) == Outcome(left, effects=effects)


def test_a_new_save_takes_the_file_before_the_song_downloads_again() -> None:
    asked = DownloadAsked(f"youtube:{ID}", "One")
    done = download_asked(State().put(LIBRARY), asked)
    get = DownloadAudio(asked.ref, asked.ref)
    assert done.effects == (*GOES, SaveShelf((), asked=(asked,)), get)
    assert done.state[LibraryState].removed == AGAIN


def test_the_undo_ends_with_no_delete_under_a_measure_or_after_a_new_save() -> None:
    for start in (replace(LIBRARY, analyzing=ID), replace(LIBRARY, removed=AGAIN)):
        left = State().put(replace(start, removed=(OTHER,)))
        assert waited(State().put(start), OVER) == Outcome(left)
    put_back = State().put(LibraryState((RECORD,), removed=(OTHER,)))
    assert waited(put_back, OVER) == Outcome(put_back)
