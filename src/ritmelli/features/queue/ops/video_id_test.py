import pytest

from ritmelli.features.queue.ops.video_id import video_id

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
        ),
        (
            f"https://www.youtube.com/live/{ID}",
            f"https://www.youtube.com/@channel https://example.com/?v={ID}",
            "thunderstruck",
        ),
    ],
)
def test_a_link_of_another_site_or_a_text_with_no_id_gives_none(
    given: tuple[str, ...],
) -> None:
    assert [video_id(text) for text in given] == [None] * len(given)
