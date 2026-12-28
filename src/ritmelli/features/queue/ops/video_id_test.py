import pytest

from ritmelli.features.queue.ops.video_id import LINK, direct_id, video_id

ID = "dQw4w9_gX-Q"


@pytest.mark.parametrize(
    "given",
    [
        (
            ID,
            f"https://www.youtube.com/watch?list=x&v={ID}&t=1",
            f"https://youtu.be/watch?v={ID}",
            f"https://m.youtube.com/shorts/{ID}",
            f"https://www.youtube-nocookie.com/embed/{ID}",
            f"https://www.youtubekids.com/watch?v={ID}",
        ),
        (
            f"youtube.com?v={ID}",
            f"youtube.com/watch?rv=bbbbbbbbbbb&amp;v={ID}",
            f"youtube.com/#!v={ID}",
            f"youtube.com/watch?v=bbbbbbbbbbb#/embed/{ID}",
            f"m.youtube.com#/watch?v={ID}",
            f"YouTu.be/{ID}",
            f"HTTPS://WWW.YOUTUBE.COM:443/watch?v={ID}",
        ),
        (
            f"Look: https://youtu.be/{ID}",
            f"見てyoutu.be/{ID}",
            f'<iframe src="https://www.youtube.com/embed/{ID}"></iframe>',
            f"https://www.youtube.com/@channel https://youtu.be/{ID}",
        ),
    ],
)
def test_an_id_and_a_link_of_youtube_give_the_id(given: tuple[str, ...]) -> None:
    assert [video_id(text) for text in given] == [ID] * len(given)


@pytest.mark.parametrize(
    "given",
    [
        (
            "https://www.facebook.com/watch/?v=1234567890123456",
            f"https://notyoutube.com/watch?v={ID}",
            f"https://my-youtube.com/watch?v={ID}",
            f"https://youtube.com.example.com/watch?v={ID}",
        ),
        (
            f"https://example.com/?u=https://youtu.be/{ID}",
            f"https://example.com/youtu.be/{ID}",
            f"https://example.com?youtu.be/{ID}",
            f"https://example.com#youtu.be/{ID}",
            f"https://example.com/www.youtube.com/embed/{ID}",
            f"https://example.com?u=www.youtube.com/embed/{ID}",
            f"https://example.com#www.youtube.com/embed/{ID}",
            f"https://www.youtube.com/@channel https://example.com/?v={ID}",
            "thunderstruck",
        ),
    ],
)
def test_a_link_of_another_site_or_a_text_with_no_id_gives_none(
    given: tuple[str, ...],
) -> None:
    assert [video_id(text) for text in given] == [None] * len(given)


def test_a_direct_link_keeps_its_address_but_identifies_the_video() -> None:
    assert LINK.search(f"remix v={ID}")
    for path in ("live", "v", "e", "#/e"):
        link = f"https://www.youtube.com/{path}/{ID}"
        assert video_id(link) is None
        assert video_id(f"{link}?v=bbbbbbbbbbb") is None
        assert direct_id(link) == ID
        assert direct_id(f"{link}/#t=30") == ID
        assert direct_id(f"{link}x") is None
        assert direct_id(f"https://example.com/{path}/{ID}") is None
        assert direct_id(f"https://youtube.com/redirect?url=/{path}/{ID}") is None
    for route in ("v", "embed", "shorts"):
        assert direct_id(f"https://youtube.googleapis.com/{route}/{ID}?version=3") == ID
    assert direct_id(f"https://youtube.googleapis.com/v/{ID}x") is None
    assert direct_id(f"https://notyoutube.googleapis.com/v/{ID}") is None
    assert direct_id(f"https://youtube.googleapis.com.example.com/v/{ID}") is None
