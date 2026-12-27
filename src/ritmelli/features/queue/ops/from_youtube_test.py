from dataclasses import replace

from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.queue.ops.from_youtube import (
    from_youtube,
    pasted_from_youtube,
    youtube_answered,
)
from ritmelli.kernel import State

ID = "private-keY"


def test_only_a_song_asked_by_the_id_of_its_video_is_sure() -> None:
    asked = {
        f"youtube:{ID}": True,
        f"youtube:{ID}s": False,
        f"youtube:https://www.youtube.com/watch?v={ID}": False,
        f"shelf:{ID}": False,
    }
    assert {each: from_youtube(each) for each in asked} == asked


def test_a_pasted_link_is_sure_when_it_names_the_video_and_an_id_alone_is_not() -> None:
    consent = "https://consent.youtube.com/m?continue=http%3A%2F%2F127.0.0.1%2F"
    given = {
        f"https://youtu.be/{ID}": True,
        f"https://www.youtube.com/watch?v={ID}": True,
        f"{consent}{ID}.mp3": False,
        f"https://127.0.0.1/youtu.be/{ID}.mp3": False,
        ID: False,
    }
    assert {each: pasted_from_youtube(each) for each in given} == given


def test_an_answered_id_is_sure_if_asked_for_and_no_record_of_it_is_not() -> None:
    ref, live = f"youtube:{ID}", f"youtube:https://www.youtube.com/live/{ID}"
    job = Download(ref, "download", "", "running", 0.0, None, None, False, 0.0)
    plain = Record("r1", "Mine", 180.0, ID, None, None, "")
    sure, other = replace(plain, from_youtube=True), replace(plain, youtube_id="other")
    asked = LibraryState(shelf=(sure, other), downloads=(replace(job, id=live), job))
    given = (
        (asked, (ref, ID), True),
        (asked, (ref, "abcdefghijk"), False),
        (asked, (live, ID), False),
        (replace(asked, shelf=(sure, plain)), (ref, ID), False),
        (replace(asked, downloads=asked.downloads[:1]), (ref, ID), False),
        (LibraryState(unread=("library/shelf.json",)), (ref, ID), True),
    )
    told = [youtube_answered(State().put(library), *of) for library, of, _ in given]
    assert told == [sure for *_, sure in given]
