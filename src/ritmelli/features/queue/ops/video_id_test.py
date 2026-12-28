import json

import pytest

from ritmelli.features.queue.ops import video_id as links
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
            f"見てhttps://youtu.be/{ID} https://example.com/#/watch?v=bbbbbbbbbbb",
            f"Look https://youtube.com/live/{ID} now",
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
            f"nothttps://youtube.com/watch?v={ID}",
            f"https://youtube.com/watch?rv=https://youtu.be/{ID}",
            f"https://youtube.com/watch#t=60&rv=https://youtube.com/watch?v={ID}",
            f"https://youtube.com/watch?rv=https://youtube.com/watch?v={ID}",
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


def test_links_match_in_the_app_and_browser(pytestconfig: pytest.Config) -> None:
    rules = pytestconfig.rootpath / "ui/src/pieces/video-routes.js"
    routes = json.dumps([rule.pattern for rule in links.ROUTES])
    assert rules.read_text("utf-8") == (
        "// Generated from video_id.py by video_id_test.py.\n"
        f'export const ADDRESS = new RegExp({json.dumps(links.ADDRESS.pattern)}, "i");\n'
        f"export const ROUTES = {routes}.map((rule) => new RegExp(rule));\n"
    )
    for path in "watch?rv=x&amp;v= #!v= #v= watch?v=bbbbbbbbbbb#/embed/".split():
        assert video_id(f"youtube.com/{path}{ID}") == ID
    for suffix in ("#/v/bbbbbbbbbbb", "#/watch?v=bbbbbbbbbbb"):
        assert video_id(f"https://YouTu.be/{ID}{suffix}") == ID
    assert not links.LINK.search(f"watch?rv={ID}")
    for prefix in "v= ?v= &v= ;v= #v= #!v= youtu.be/ shorts/ embed/".split():
        assert links.LINK.search(f"remix {prefix}{ID}")
    for path in ("live", "v", "e", "#/e"):
        link = f"https://www.youtube.com/{path}/{ID}"
        for suffix in ("", "?v=bbbbbbbbbbb", "/#t=30"):
            assert links.video_target(link + suffix) == (None, ID)
        assert links.video_target(link + "x") == (None, None)
        assert links.video_target(f"https://example.com/{path}/{ID}") == (None, None)
        redirected = f"https://youtube.com/redirect?url=/{path}/{ID}"
        assert links.video_target(redirected) == (None, ID if path == "#/e" else None)
    for site in ("xyoutube.googleapis.com", "youtube.googleapis.com.example.com"):
        assert links.video_target(f"https://{site}/v/{ID}") == (None, None)
