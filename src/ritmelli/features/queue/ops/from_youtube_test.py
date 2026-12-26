from ritmelli.features.queue.ops.from_youtube import from_youtube, pasted_from_youtube

ID = "private-keY"


def test_only_a_song_asked_by_the_id_of_its_video_is_sure() -> None:
    asked = {
        f"youtube:{ID}": True,
        f"youtube:{ID}s": False,
        f"youtube:http://127.0.0.1/{ID}": False,
        f"youtube:https://www.youtube.com/watch?v={ID}": False,
        f"shelf:{ID}": False,
        f"mock:{ID}": False,
    }
    assert {each: from_youtube(each) for each in asked} == asked


def test_a_pasted_link_is_sure_when_it_names_the_video_and_an_id_alone_is_not() -> None:
    consent = "https://consent.youtube.com/m?continue=http%3A%2F%2F127.0.0.1%2F"
    given = {
        f"https://youtu.be/{ID}": True,
        f"https://www.youtube.com/watch?v={ID}": True,
        f"https://www.youtube.com/live/{ID}": False,
        f"{consent}{ID}.mp3": False,
        f"https://127.0.0.1/youtu.be/{ID}.mp3": False,
        f"http://127.0.0.1/{ID}.mp3": False,
        ID: False,
    }
    assert {each: pasted_from_youtube(each) for each in given} == given
