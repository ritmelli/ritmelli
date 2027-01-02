from dataclasses import replace

from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.queue.ops.track_video import track_video
from ritmelli.kernel import State

ADDED = "2026-01-01T00:00:00+00:00"
ID = "abcdefghijk"
LOCAL = Record("r1", "One", None, None, None, None, ADDED)
SAVED = Record("r2", "Two", None, ID, None, None, ADDED)
LINKED = Record("r3", "Three", None, "1234567890", None, None, ADDED)
SURE = replace(SAVED, id="r4", from_youtube=True)
LINK = "https://example.com/two"
GOT = Download(f"youtube:{LINK}", "download", "", "done", 1.0, None, "r3", False, 0)


def test_a_video_is_its_id_or_link_and_a_download_goes_first_unless_sure() -> None:
    shelf = (LOCAL, SAVED, LINKED, SURE)
    downloads = (GOT, replace(GOT, record_id="r4"))
    shelf = State().put(LibraryState(shelf=shelf, downloads=downloads))
    refs = (f"youtube:{LINK}", "shelf:r2", "shelf:r1", "shelf:r3", "shelf:r4")
    videos = [LINK, ID, None, LINK, ID]
    assert [track_video(shelf, each) for each in refs] == videos
