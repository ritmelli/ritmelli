from dataclasses import replace

from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.on_downloaded_test import ADDED, LINK, RECORD
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import State
from ritmelli.sources.effects import DownloadAudio, Downloaded, Hit
from ritmelli.storage.effects import AudioFile, SaveShelf


def test_a_record_saved_again_keeps_the_link_of_now_and_a_recording_none() -> None:
    ref, hit = f"youtube:{LINK}", Hit("youtube:two~1", "New", 180.0, None, None)
    asked, files = DownloadAudio(ref, ref), (AudioFile("two~1", "two~1.mp3"),)
    old = replace(RECORD, id="two~1", title="Mine")
    for before in (old, replace(old, link="https://example.com/gone")):
        start = State().put(LibraryState(shelf=(RECORD, before)))
        for of, link in ((asked, LINK), (replace(asked, endless=True), None)):
            done = downloaded(start, Downloaded(of, "two~1.mp3", hit, ADDED))
            shelf = (RECORD, replace(old, link=link))
            assert done.state[LibraryState].shelf == shelf
            assert done.effects == (SaveShelf(shelf, files, ended=(ref,)),)
