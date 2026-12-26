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


def test_a_name_out_of_a_link_adds_a_hash_is_no_video_id_and_a_site_keeps_its() -> None:
    expected = {
        "Generic": "aa~561a78dd",
        "HTML5MediaEmbed": "aa~561a78dd",
        "WordpressMiniAudioPlayerEmbed": "aa~561a78dd",
        "WordpressPlaylistEmbed": "aa~561a78dd",
        "Youtube": "aa",
        "Soundcloud": "aa",
    }
    link = "http://example.com/a.mp3"
    given = {key: ids.id_of("aa", key, link) for key in expected}
    assert given == expected
    with pytest.raises(ValueError, match="not a YouTube video id"):
        ids.video_id(given["Generic"])


def test_an_id_with_the_form_of_a_video_id_is_one_only_from_youtube() -> None:
    expected = {
        ("UGlrF9o9b-Q", "Youtube"): "UGlrF9o9b-Q",
        ("UGlrF9o9b-Q", "BitChute"): "UGlrF9o9b-Q~BitChute",
        ("_ljssSoDLkw", "Instagram"): "_ljssSoDLkw~Instagram",
        ("v1536751224", "TwitchVod"): "v1536751224~TwitchVod",
        ("aYAGB11YrSs", "YoutubeWebArchive"): "aYAGB11YrSs~YoutubeWebArchive",
        ("-0938475612", "Other"): "-0938475612~Other",
        ("20938475612", "Other"): "20938475612~Other",
        ("evanescence", "Generic"): "evanescence~561a78dd",
        ("293847561", "Soundcloud"): "293847561",
        ("2093847561", "Soundcloud"): "2093847561",
        ("BV1xx411c7mD", "BiliBili"): "BV1xx411c7mD",
        ("7331.234.56", "Other"): "7331.234.56",
    }
    link = "http://example.com/a.mp3"
    given = {key: ids.id_of(*key, link) for key in expected}
    assert given == expected
    named = [name for name in given.values() if ids.VIDEO_ID.match(name)]
    assert named == ["UGlrF9o9b-Q"]
