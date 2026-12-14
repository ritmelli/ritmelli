from typing import Any

import pytest

from ritmelli.sources.youtube import album, client
from ritmelli.sources.youtube.fakes_test import FakeMusic, plant_music

VIDEO = client.hit(
    "abcdefghijk", "Lumen Vale - Paper Moons (Official Video)", 263.0, "Lumen Vale"
)
QUERY = "Lumen Vale - Paper Moons"
UPLOAD = "Lumen Vale prod. Glass Tide \u2013 Paper Moons"
MIX = "Lumen Vale ft. Nora- Quill -Tide - Paper Moons"
VIDEO_WORDS = (
    "Official Oficial Video Videoclipe Music Música Audio Lyrics Lyric Letra Clipe"
    " Clip HD 4K Visualizer MV x e y and"
)
TRACK: dict[str, Any] = {
    "videoId": "bcdefghijkl",
    "title": "Paper Moons",
    "artists": [{"name": "Lumen Vale"}],
    "duration_seconds": 234,
    "thumbnails": [
        {"url": "https://lh3.googleusercontent.com/small=w60-h60-l90-rj", "width": 60},
        {
            "url": "https://lh3.googleusercontent.com/large=w120-h120-l90-rj",
            "width": 120,
        },
    ],
}
ALBUM = {
    "ref": "youtube:bcdefghijkl",
    "title": "Paper Moons",
    "artist": "Lumen Vale",
    "cover": "https://lh3.googleusercontent.com/large=w544-h544-l90-rj",
    "duration": 234,
}


class SongSearch(FakeMusic):
    def __init__(self, pages: list[list[dict[str, Any]]]) -> None:
        super().__init__("visitor-1", {})
        self.pages = pages
        self.asked: list[tuple[str, dict[str, object]]] = []

    def search(self, query: str, **options: object) -> Any:
        self.asked.append((query, options))
        return self.pages.pop(0)


def plant(monkeypatch: pytest.MonkeyPatch, *pages: list[dict[str, Any]]) -> SongSearch:
    search = SongSearch(list(pages))
    plant_music(monkeypatch, search)
    return search


def without(field: str) -> dict[str, Any]:
    return {key: value for key, value in TRACK.items() if key != field}


def test_the_first_same_song_with_a_video_id_gives_its_cover_at_544_px_or_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = [TRACK | {"videoId": "bad id"}, TRACK | {"videoId": None}, TRACK]
    short_artist = TRACK | {"artists": [{"name": "Lumen"}], "thumbnails": None}
    search = plant(monkeypatch, first, [short_artist])
    found = [album.find(VIDEO, "video"), album.find(VIDEO, "video")]
    assert found == [ALBUM, ALBUM | {"artist": "Lumen", "cover": None}]
    assert search.asked == [(QUERY, {"filter": "songs", "limit": 3})] * 2


def test_no_album_track_past_the_first_three_songs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    other = TRACK | {"title": "Glass Tide"}
    plant(monkeypatch, [other, other, other, TRACK])
    assert album.find(VIDEO, "video") is None


def test_a_song_with_other_words_or_other_artists_is_another_song(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    others = [
        TRACK | {"title": "Paper Moons (Remix)"},
        TRACK | {"title": "Moons"},
        TRACK | {"title": "Paper Moons Producer"},
        TRACK | {"title": "Paper Moons MusicProd"},
        TRACK | {"artists": [{"name": "Nora Quill"}]},
        without("artists"),
    ]
    named = client.hit(
        "abcdefghijk", "Lumen Vale (Official Video)", 263.0, "Lumen Vale"
    )
    untitled = [TRACK | {"title": "Video"}]
    plant(monkeypatch, *([other, TRACK] for other in others), untitled)
    found = [album.find(VIDEO, "video") for _ in others]
    assert found == [ALBUM] * len(others)
    assert album.find(named, "video") is None


def test_a_song_may_be_150_s_shorter_or_20_s_longer_than_the_video(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pages = (
        [
            without("duration_seconds"),
            TRACK | {"duration_seconds": 112},
            TRACK | {"duration_seconds": 113},
        ],
        [TRACK | {"duration_seconds": 284}, TRACK | {"duration_seconds": 283}],
    )
    plant(monkeypatch, *pages)
    found = [album.find(VIDEO, "video") for _ in pages]
    assert found == [ALBUM | {"duration": 113}, ALBUM | {"duration": 283}]


def test_the_search_drops_the_video_words_and_names_the_channel_only_of_a_clip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clip = client.hit(
        "abcdefghijk",
        "Paper Moons (feat. Nora Quill) [Night Remix]",
        263.0,
        "Lumen Vale",
    )
    upload = client.hit(
        "abcdefghijk",
        f"{UPLOAD} [featuring Nora Quill] ({VIDEO_WORDS})",
        263.0,
        "Glass Tide Lyrics",
    )
    mix = client.hit("abcdefghijk", MIX, 263.0, None)
    remix = TRACK | {"title": "Paper Moons (Night Remix)"}
    search = plant(monkeypatch, [remix], [TRACK], [TRACK])
    found = [
        album.find(clip, "video"),
        album.find(upload, "upload"),
        album.find(mix, None),
    ]
    assert found == [ALBUM | {"title": "Paper Moons (Night Remix)"}, ALBUM, ALBUM]
    assert [query for query, _ in search.asked] == [
        "Lumen Vale Paper Moons [Night Remix]",
        UPLOAD,
        MIX,
    ]
