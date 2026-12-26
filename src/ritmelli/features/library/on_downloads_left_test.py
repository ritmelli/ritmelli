from ritmelli.features.library.on_downloads_left import downloads_left
from ritmelli.features.library.state import DownloadAsked as Asked
from ritmelli.features.library.state import DownloadsLeft, LibraryState, Record
from ritmelli.kernel import State
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage.effects import SaveShelf

LINK = "youtube:https://example.com/two.mp3"
MIXED = "youtube:aBcDeFgHiJk"
HERE = Record("AbCdEfGhIjK", "Here", 9.0, "AbCdEfGhIjK", None, None, "2000")


def test_one_write_goes_for_all_and_a_song_on_the_shelf_is_not_asked_again() -> None:
    here = "youtube:AbCdEfGhIjK"
    left = (Asked(LINK, " Two "), Asked(here, "Here"), Asked(MIXED, "One"))
    start = State().put(LibraryState(shelf=(HERE,)))
    done = downloads_left(start, DownloadsLeft(left))
    sent = (DownloadAudio(LINK, LINK), DownloadAudio(MIXED, MIXED))
    assert done.effects == (SaveShelf((HERE,), ended=(here,)), *sent)
    cards = [(each.id, each.label) for each in done.state[LibraryState].downloads]
    assert cards == [(LINK, " Two "), (MIXED, "One")]
