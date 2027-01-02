from ritmelli.features.library.on_downloads_left import downloads_left
from ritmelli.features.library.state import DownloadAsked as Asked
from ritmelli.features.library.state import DownloadsLeft, LibraryState, Record
from ritmelli.kernel import State, message
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage.effects import SaveShelf

LINK = "youtube:https://example.com/two.mp3"
MIXED = "youtube:aBcDeFgHiJk"
HERE = Record("AbCdEfGhIjK", "Here", 9.0, "AbCdEfGhIjK", None, None, "2000")
SHELF = "youtube:AbCdEfGhIjK"
LEFT = (Asked(LINK, "Two", save=True), Asked(SHELF, "Here"), Asked(MIXED, "One"))
START = State().put(LibraryState(shelf=(HERE,)))
ENDED = SaveShelf((HERE,), ended=(SHELF,))


def test_a_song_on_the_shelf_ends_and_the_others_are_asked_for_again() -> None:
    done = downloads_left(START, DownloadsLeft(LEFT, counted=True))
    sent = (DownloadAudio(LINK, LINK), DownloadAudio(MIXED, MIXED))
    assert done.effects == (ENDED, *sent)
    jobs = done.state[LibraryState].downloads
    cards = [(e.id, e.kind, e.label, e.status) for e in jobs]
    two, one = (LINK, "save", "Two"), (MIXED, "download", "One")
    assert cards == [(*two, "running"), (*one, "running")]
    only = downloads_left(START, DownloadsLeft(LEFT[:1], counted=True))
    assert only.effects == sent[:1]


def test_a_start_that_was_not_counted_asks_for_nothing_and_each_song_says_why() -> None:
    done = downloads_left(START, DownloadsLeft(LEFT, counted=False))
    assert done.effects == (ENDED,)
    why = message(downloads_left.__module__, "download.not_counted")
    jobs = done.state[LibraryState].downloads
    cards = [(each.id, each.label, each.status, each.error) for each in jobs]
    assert cards == [(LINK, "Two", "error", why), (MIXED, "One", "error", why)]
