from dataclasses import replace

from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.as_stream import as_stream
from ritmelli.features.queue.ops.track_video import track_video
from ritmelli.kernel import State

ADDED = "2026-01-01T00:00:00+00:00"
ID = "abcdefghijk"
LOCAL = Record("r1", "One", None, None, None, None, ADDED)
SAVED = Record("r2", "Two", None, ID, None, None, ADDED)
LINKED = Record("r3", "Three", None, "1234567890", None, None, ADDED)
LINK = "https://example.com/two"
GOT = Download(f"youtube:{LINK}", "download", "", "done", 1.0, None, "r3", False, 0)


def test_a_video_is_its_id_or_link_and_a_record_s_download_goes_first() -> None:
    shelf = State().put(LibraryState(shelf=(LOCAL, SAVED, LINKED), downloads=(GOT,)))
    refs = (f"youtube:{LINK}", "shelf:r2", "shelf:r1", "shelf:r3")
    videos = [LINK, ID, None, LINK]
    assert [track_video(shelf, each) for each in refs] == videos


def test_a_link_on_the_record_or_track_plays_without_a_download() -> None:
    record = replace(LINKED, youtube_id=LINK)
    state = State().put(LibraryState(shelf=(record,)))
    track = Track("shelf:r3", "Three")
    assert as_stream(state, track) == Track(GOT.id, "Three")
    retained = replace(track, video=LINK)
    shelf = State().put(LibraryState(shelf=(LINKED,)))
    assert as_stream(shelf, retained) == replace(retained, ref=GOT.id)


def test_a_download_with_a_storage_id_cannot_replace_the_link_of_the_record() -> None:
    stored = replace(GOT, id=f"youtube:{LINKED.youtube_id}")
    library = LibraryState(shelf=(LINKED,), downloads=(stored, GOT))
    track = Track("shelf:r3", "Three")
    assert as_stream(State().put(library), track) == Track(GOT.id, "Three")
