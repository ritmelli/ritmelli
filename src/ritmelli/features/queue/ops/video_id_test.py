import pytest

from ritmelli.features.queue.ops.video_id import video_id

ID = "dQw4w9_gX-Q"
PLAYLIST = "videoseries?list=x&v=abcdefghijk"


@pytest.mark.parametrize(
    "given",
    [
        (
            ID,
            f"https://www.youtube.com/watch?list=x&v={ID}&t=1",
            f"https://youtu.be/watch?v={ID}",
            f"https://m.youtube.com/shorts/{ID}",
            f"https://www.youtube-nocookie.com/embed/{ID}?v=abcdefghijk",
            f"https://www.youtubekids.com/watch?v={ID}",
            f"https://www.youtube.com/watch?rv=abcdefghijk&v={ID}",
            f"https://www.youtube.com/watch%3Fv={ID}",
            f"https://www.youtube.com/watch%253Fapp=desktop%253Bv={ID}",
            f"https://www.youtube.com/v/{ID}&hl=en",
            f"https://www.youtube.com/e/{ID}/",
            f"https://www.youtube.com/live/{ID}?si=x",
            f"https://youtube.googleapis.com/v/{ID}?v=abcdefghijk",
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
            f"https://www.youtube.com/embed/{PLAYLIST} https://youtu.be/{ID}",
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
            "https://www.youtube.com/@channel/live",
            f"https://www.youtube.com/redirect?q=https://example.com/v/{ID}",
            f"https://www.youtube.com/@channel https://example.com/?v={ID}",
            "thunderstruck",
            *(
                f"https://www.youtube.com/{path}/{player}"
                for path in ("embed", "v", "e", "live", "shorts")
                for player in (PLAYLIST, f"live_stream?channel=x&v={ID}")
            ),
        ),
    ],
)
def test_a_link_of_another_site_or_a_text_with_no_id_gives_none(
    given: tuple[str, ...],
) -> None:
    assert [video_id(text) for text in given] == [None] * len(given)
