import pytest

from ritmelli.sources.youtube import client
from ritmelli.sources.youtube.fakes_test import plant_youtube_dl
from ritmelli.sources.youtube.search import search

PAGE = "https://www.youtube.com/results?search_query=paper%20moons"
WATCH = "https://www.youtube.com/watch?v=abcdefghijk"
VIDEO = {
    "id": "abcdefghijk",
    "title": "Paper Moons",
    "duration": 186.0,
    "channel": "Lumen Vale",
    "uploader": "Lumen Vale Topic",
}
HIT = client.hit("abcdefghijk", "Paper Moons", 186.0, "Lumen Vale")


def test_the_results_page_keeps_only_the_videos(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entries = [
        VIDEO,
        {"id": "UCabcdefghijklmnopqrstuv", "title": "Lumen Vale"},
        {"url": "https://www.youtube.com/hashtag/lumenvale", "title": "#lumenvale"},
        {"id": "bcdefghijkl", "title": "Glass Tide", "uploader": "Lumen Vale"},
    ]
    plant_youtube_dl(monkeypatch, {PAGE: {"entries": entries}})
    assert search("paper moons", 8, 0) == [
        HIT,
        client.hit("bcdefghijkl", "Glass Tide", None, "Lumen Vale"),
    ]


def test_a_later_page_is_a_slice_of_the_videos_with_headroom(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    videos = [{"id": f"abcdefghij{n}", "title": f"Lumen {n}"} for n in range(5)]
    playlist = {"id": "PLabcdefghijklmnopqrstuvwxyz012345", "title": "Lumen"}
    entries = [*videos[:2], playlist, *videos[2:]]
    made = plant_youtube_dl(monkeypatch, {PAGE: {"entries": entries}})
    assert search("paper moons", 2, 2) == [
        client.hit(f"abcdefghij{n}", f"Lumen {n}", None, None) for n in (2, 3)
    ]
    flat = {"extract_flat": "in_playlist", "noplaylist": True, "playlistend": 12}
    assert [(fake.options, fake.downloads) for fake in made] == [
        (client.options() | flat | {"compat_opts": set[str]()}, [False])
    ]


def test_a_pasted_link_finds_its_video_not_its_list_and_an_11_letter_word_the_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = "https://www.youtube.com/results?search_query=lumenvalley"
    tide = VIDEO | {"id": "bcdefghijkl", "title": "Glass Tide"}
    plant_youtube_dl(monkeypatch, {WATCH: VIDEO, page: {"entries": [tide, VIDEO]}})
    link = f"{WATCH}&list=PLabcdefghijklmnopqrstuvwxyz012345"
    assert search(link, 8, 0) == [HIT]
    found = client.hit("bcdefghijkl", "Glass Tide", 186.0, "Lumen Vale")
    assert search("lumenvalley", 8, 0) == [found, HIT]


def test_a_pasted_link_has_no_later_page(monkeypatch: pytest.MonkeyPatch) -> None:
    plant_youtube_dl(monkeypatch, {})
    assert search("https://youtu.be/abcdefghijk", 8, 8) == []
