import pytest

from ritmelli.sources.youtube import ids


def test_a_video_id_becomes_its_watch_link() -> None:
    assert ids.target("abc-efgh_jk") == "https://www.youtube.com/watch?v=abc-efgh_jk"


def test_a_link_goes_as_it_is() -> None:
    for link in ("http://example.com/a.mp3", "https://youtu.be/abcdefghijk"):
        assert ids.target(link) == link


def test_a_text_that_is_no_id_nor_link_is_refused_and_an_id_has_a_thumb() -> None:
    with pytest.raises(ValueError, match="not a video id or a link"):
        ids.target("paper moons")
    assert (
        ids.thumb("abcdefghijk") == "https://i.ytimg.com/vi/abcdefghijk/mqdefault.jpg"
    )


def test_the_video_id_of_an_id_and_of_a_link() -> None:
    given = (
        "abcdefghijk",
        "https://www.youtube.com/watch?v=abcdefghijk",
        "https://youtu.be/abcdefghijk",
    )
    assert [ids.video_id(text) for text in given] == ["abcdefghijk"] * 3
    with pytest.raises(ValueError, match="not a YouTube video id"):
        ids.video_id("https://example.com/a.mp3")


def test_a_direct_link_adds_its_hash_to_the_id_and_the_id_of_a_site_stays() -> None:
    link = "http://example.com/a.mp3"
    given = {
        key: ids.id_of("abcdefghijk", key, link)
        for key in ("Generic", "Youtube", "Soundcloud")
    }
    assert given == {
        "Generic": "abcdefghijk~561a78dd",
        "Youtube": "abcdefghijk",
        "Soundcloud": "abcdefghijk",
    }


def test_the_id_of_a_direct_link_is_no_video_id_whatever_the_name_of_its_file() -> None:
    for name in ("v=", *("a" * length for length in range(12))):
        direct = ids.id_of(name, "Generic", "http://example.com/a.mp3")
        with pytest.raises(ValueError, match="not a YouTube video id"):
            ids.video_id(direct)
