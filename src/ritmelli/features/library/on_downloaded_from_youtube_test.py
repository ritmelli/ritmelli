from dataclasses import replace

from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.kernel import State
from ritmelli.sources.effects import DownloadAudio, Downloaded, Hit

ID = "private-keY"
VIDEO = f"youtube:{ID}"
LINK = f"youtube:https://example.com/video/{ID}"
PLAIN = Record(ID, "Two", 180.0, ID, None, None, "")
SURE = replace(PLAIN, from_youtube=True)


def sure(ref: str, *shelf: Record) -> bool:
    hit = Hit(VIDEO, "Two", 180.0, "Channel", None)
    event = Downloaded(DownloadAudio(ref, ref), f"{ID}.mp3", hit, "")
    done = downloaded(State().put(LibraryState(shelf=shelf)), event)
    (record,) = done.state[LibraryState].shelf
    return record.from_youtube


def test_a_new_record_is_sure_only_when_its_download_was_asked_by_its_own_id() -> None:
    asked = {VIDEO: True, LINK: False, "youtube:abcdefghijk": False}
    assert {each: sure(each) for each in asked} == asked


def test_a_record_on_the_shelf_keeps_its_file_and_whether_it_is_sure() -> None:
    assert [sure(ref, PLAIN) for ref in (VIDEO, LINK)] == [False, False]
    assert [sure(ref, SURE) for ref in (VIDEO, LINK)] == [True, True]
