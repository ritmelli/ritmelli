from dataclasses import replace

from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.on_downloaded_test import ADDED, LINK, RECORD
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import State
from ritmelli.sources.effects import DownloadAudio, Downloaded, Hit


def test_a_record_saved_again_by_a_link_keeps_the_link_of_now() -> None:
    ref, hit = f"youtube:{LINK}", Hit("youtube:two~1", "New", 180.0, None, None)
    event = Downloaded(DownloadAudio(ref, ref), "two~1.mp3", hit, ADDED)
    old = replace(RECORD, id="two~1", title="Mine")
    for before in (old, replace(old, link="https://example.com/gone")):
        start = State().put(LibraryState(shelf=(RECORD, before)))
        shelf = downloaded(start, event).state[LibraryState].shelf
        assert shelf == (RECORD, replace(old, link=LINK))
