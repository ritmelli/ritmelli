from ritmelli.features.library.on_downloads_left import downloads_left
from ritmelli.features.library.state import DownloadAsked as Asked
from ritmelli.features.library.state import DownloadsLeft, LibraryState, Record
from ritmelli.kernel import State, message
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage.effects import SaveShelf

LINK = "youtube:https://example.com/two.mp3"
MIXED = "youtube:aBcDeFgHiJk"
HERE = Record("AbCdEfGhIjK", "Here", 9.0, "AbCdEfGhIjK", None, None, "2000")


def test_only_a_counted_start_asks_for_songs_still_missing_from_the_shelf() -> None:
    here = "youtube:AbCdEfGhIjK"
    left = (Asked(LINK, "Two"), Asked(here, "Here"), Asked(MIXED, "One"))
    start = State().put(LibraryState(shelf=(HERE,)))
    done = downloads_left(start, DownloadsLeft(left, counted=True))
    sent = (DownloadAudio(LINK, LINK), DownloadAudio(MIXED, MIXED))
    assert done.effects == (SaveShelf((HERE,), ended=(here,)), *sent)
    cards = [(e.id, e.label, e.status) for e in done.state[LibraryState].downloads]
    assert cards == [(LINK, "Two", "running"), (MIXED, "One", "running")]
    only = downloads_left(start, DownloadsLeft(left[:1], counted=True))
    assert only.effects == sent[:1]
    failed = downloads_left(start, DownloadsLeft(left, counted=False))
    assert failed.effects == done.effects[:1]
    why = message(downloads_left.__module__, "download.not_counted")
    jobs = failed.state[LibraryState].downloads
    errors = [(each.id, each.label, each.status, each.error) for each in jobs]
    assert errors == [(LINK, "Two", "error", why), (MIXED, "One", "error", why)]
