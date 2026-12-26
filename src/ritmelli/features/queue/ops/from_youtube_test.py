from dataclasses import replace
from itertools import product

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
SURE = Record(ID, "My song", 180.0, ID, "cover", "Channel", "", from_youtube=True)
MINE = replace(
    SURE,
    title="My band - Own  SONG (live) ",
    channel=" MyBand  VEVO - Topic",
    thumb=f"https://i.ytimg.com/vi/{ID}/mqdefault.jpg",
    album_title="A",
    album_artist="B",
    video_thumb="C",
    short_title="D",
)
PLAIN = replace(MINE, title="My song", channel="Channel", thumb="cover")
HEARD = replace(
    MINE,
    duration=None,
    last_position=9.0,
    plays=3,
    quick=True,
    lufs=-9.0,
    cover_looked_up=True,
    tempo=Tempo(127.46, None),
    played_at="2026",
    icon="fire",
)
USED = QueueState(
    history=(Track(VIDEO, "Page"),),
    shuffle=True,
    built_order=("q3", "q1"),
    played=(VIDEO,),
    stopped_empty=True,
    next_qid=12,
    seed=3,
    retrying=VIDEO,
    retries=1,
)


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


def test_each_song_of_the_id_but_a_similar_one_takes_the_name_of_its_record() -> None:
    tempo = Tempo(127.46, None)
    page = Entry("q1", VIDEO, "Page", 200.0, "Page channel", "page", VIDEO, tempo=tempo)
    bare = Entry("q3", VIDEO, ID, pinned=True)
    link = Entry("q4", LINK, "Page", video=ID)
    similar = Entry("q5", VIDEO, "Found", similar=True, from_youtube=True)
    pasted = Entry("q6", VIDEO, f"https://youtu.be/{ID}", from_youtube=True)
    pinned = replace(similar, qid="q10", pinned=True, from_youtube=False)
    records = (PLAIN, MINE, HEARD, replace(PLAIN, thumb=""))
    for queue, record, more in product((USED, QueueState()), records, (False, True)):
        title, channel, thumb = record.title, record.channel, record.thumb
        other = replace(page, qid="q2", ref="youtube:abcdefghijk", job=None, tempo=None)
        other = replace(other, title=title)
        answered = replace(page, qid="q7", from_youtube=True)
        requested = Entry("q8", f"youtube:{ID}", title, video=ID, from_youtube=True)
        near = replace(other, qid="q9", ref=VIDEO.lower(), from_youtube=True)
        shelved = replace(other, qid="q11", ref=f"shelf:{ID}")
        changed = (page, bare, pasted, answered, requested)
        if more:
            answered = replace(page, qid="q7", from_youtube=True, album_title="Album")
            same = Entry("q0", VIDEO, title, 200.0, channel, thumb)
            changed = (page, bare, pasted, answered, requested, same)
        items = (page, other, bare, link, similar, *changed[2:], near, pinned, shelved)
        name = {"title": title, "channel": channel, "thumb": thumb}
        named = tuple(
            replace(each, **name, from_youtube=True) if each in changed else each
            for each in items
        )
        state = State().put(replace(queue, items=items))
        left = downloaded_from_youtube(state, VIDEO, record)
        assert left == State().put(replace(queue, items=named))


def test_no_song_changes_for_an_unsure_record_another_id_or_a_download_by_a_link() -> (
    None
):
    page, link = Entry("q1", VIDEO, "Page"), Entry("q2", LINK, "Page")
    songs = (page, link, replace(page, qid="q3", from_youtube=True))
    watch = replace(link, ref=f"youtube:https://www.youtube.com/watch?v={ID}")
    for queue, sure in product((QueueState(), USED), (SURE, HEARD)):
        state = State().put(replace(queue, items=songs))
        unsure = replace(sure, from_youtube=False)
        another, near = replace(sure, id="abcdefghijk"), replace(sure, id=ID.lower())
        cases = ((VIDEO, unsure), (VIDEO, another), (VIDEO, near), (LINK, sure))
        left = [downloaded_from_youtube(state, *each) for each in cases]
        assert left == [state] * 4
        named = State().put(replace(queue, items=(page, watch)))
        assert downloaded_from_youtube(named, watch.ref, sure) == named
