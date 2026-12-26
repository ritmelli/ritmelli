from dataclasses import replace

from ritmelli.features.library.state import Record, Tempo
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.from_youtube import (
    downloaded_from_youtube,
    from_youtube,
    pasted_from_youtube,
)
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State

ID = "private-keY"
VIDEO = f"youtube:{ID}"
LINK = f"youtube:https://www.youtube.com/live/{ID}"
SURE = Record(ID, "Mine", 180.0, ID, "cover", "Channel", "", from_youtube=True)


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


def test_each_unsure_song_of_the_id_takes_the_name_of_its_record_and_keeps_the_rest() -> (
    None
):
    tempo = Tempo(127.46, None)
    page = Entry("q1", VIDEO, "Page", 200.0, "Page channel", "page", VIDEO, tempo=tempo)
    other = Entry("q2", "youtube:abcdefghijk", "Mine", 200.0, "Page channel", "page")
    bare = Entry("q3", VIDEO, ID, pinned=True)
    link = Entry("q4", LINK, "Page", video=ID)
    similar = Entry("q5", VIDEO, "Found", similar=True, from_youtube=True)
    pasted = Entry("q6", VIDEO, "Link", from_youtube=True)
    rest, played = (link, similar, pasted), (Track(VIDEO, "Page"),)
    queue = QueueState(items=(page, other, bare, *rest), history=played, next_qid=7)
    first, third = (
        replace(each, title="Mine", channel="Channel", thumb="cover", from_youtube=True)
        for each in (page, bare)
    )
    left = downloaded_from_youtube(State().put(queue), VIDEO, SURE)
    assert left == State().put(replace(queue, items=(first, other, third, *rest)))


def test_no_song_changes_for_an_unsure_record_another_id_or_a_download_by_a_link() -> (
    None
):
    songs = (Entry("q1", VIDEO, "Page"), Entry("q2", LINK, "Page"))
    state = State().put(QueueState(items=songs))
    unsure, another = replace(SURE, from_youtube=False), replace(SURE, id="abcdefghijk")
    for asked, record in ((VIDEO, unsure), (VIDEO, another), (LINK, SURE)):
        assert downloaded_from_youtube(state, asked, record) == state
