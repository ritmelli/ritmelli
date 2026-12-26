import sys
from pathlib import Path
from typing import Any

import pytest

from ritmelli.sources.youtube import client
from ritmelli.sources.youtube.fakes_test import FakeMusic, plant_music, plant_youtube_dl

PLAIN: dict[str, object] = {
    "quiet": True,
    "no_warnings": True,
    "logtostderr": True,
    "js_runtimes": {"deno": {}, "node": {}},
}
LUMEN = "UClumenvale"


class Suggesting(client.Music):
    def __init__(self, answer: dict[str, Any]) -> None:
        self.answer = answer
        self.asked: list[tuple[str, dict[str, Any]]] = []

    def _send_request(
        self, endpoint: str, body: dict[str, Any], additionalParams: str = ""
    ) -> dict[str, Any]:
        self.asked.append((endpoint, body))
        return self.answer


def column(*runs: dict[str, Any]) -> dict[str, Any]:
    return {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": list(runs)}}}


def link(channel: str, page: str) -> dict[str, Any]:
    music = {
        "browseEndpointContextMusicConfig": {"pageType": f"MUSIC_PAGE_TYPE_{page}"}
    }
    browse = {"browseId": channel, "browseEndpointContextSupportedConfigs": music}
    return {"navigationEndpoint": {"browseEndpoint": browse}}


def test_one_youtube_dl_serves_the_same_options_in_any_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made = plant_youtube_dl(monkeypatch, {})
    chosen = {"quiet": True, "noplaylist": True}
    first = client.ydl(chosen)
    again = client.ydl({"noplaylist": True, "quiet": True})
    assert [first, again, client.ydl(chosen)] == [made[0]] * 3
    assert made[0].options == chosen | {"compat_opts": set[str]()}


def test_trimmed_keeps_the_fields_the_app_reads_also_of_each_entry() -> None:
    video = {
        "id": "abcdefghijk",
        "title": "Paper Moons",
        "duration": 186,
        "channel": "Lumen Vale",
        "uploader": "Lumen Vale",
        "formats": [{"url": "https://example.com/a"}],
    }
    page = {"id": "page", "title": "Lumen", "entries": [video]}
    short = {key: value for key, value in video.items() if key != "formats"}
    assert client.trimmed(page) == {
        "id": "page",
        "title": "Lumen",
        "duration": None,
        "channel": None,
        "uploader": None,
        "entries": [short],
    }


def test_the_music_client_is_kept_only_once_it_has_a_visitor_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fakes = (FakeMusic("", {}), FakeMusic("visitor-1", {}))
    plant_music(monkeypatch, *fakes)
    given = [client.music(), client.music(), client.music()]
    assert given == [fakes[0], fakes[1], fakes[1]]


def test_the_options_take_the_tools_the_exe_ships(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(sys, "executable", str(tmp_path / "ritmelli.exe"))
    shipped = [tmp_path / "bin", tmp_path / "_internal" / "bin"]
    found = [client.options()]
    for folder in shipped:
        folder.mkdir(parents=True)
        (folder / "deno.exe").touch()
        (folder / "ffmpeg.exe").touch()
        found.append(client.options())
    assert found == [
        PLAIN,
        *(
            PLAIN
            | {
                "js_runtimes": {"deno": {"path": str(folder / "deno.exe")}, "node": {}},
                "ffmpeg_location": str(folder / "ffmpeg.exe"),
            }
            for folder in shipped
        ),
    ]


def test_a_hit_a_duration_and_the_artists_of_a_track() -> None:
    assert client.hit("abcdefghijk", "Paper Moons", 186.0, None) == {
        "ref": "youtube:abcdefghijk",
        "title": "Paper Moons",
        "duration": 186.0,
        "channel": None,
        "thumb": "https://i.ytimg.com/vi/abcdefghijk/mqdefault.jpg",
    }
    assert [client.seconds("3:06"), client.seconds(None)] == [186, None]
    named = {"artists": [{"name": "Lumen Vale"}, {}, {"name": "Paper Moons"}]}
    assert client.artists(named) == "Lumen Vale, Paper Moons"
    assert client.artists({"artists": None}) is None


def test_both_shapes_give_the_same_suggestions_past_what_is_unknown() -> None:
    by = {"text": "Lumen Vale", **link(LUMEN, "ARTIST")}
    album = {"text": "Paper Moons", **link("MPREb_paper", "ALBUM")}
    song = {
        "playlistItemData": {"videoId": "abcdefghijk"},
        "flexColumns": [
            column({"text": "Paper Moons"}),
            column({"text": "Song"}, {"text": " • "}, by, {"text": " • 1M plays"}),
            column(album),
        ],
    }
    video = {
        "playlistItemData": {"videoId": "cdefghijklm"},
        "flexColumns": [
            column({"text": "Glass Tide"}),
            column({"text": "Video • 58M views"}),
        ],
    }
    artist = link("UCkipash", "ARTIST") | {"flexColumns": [column({"text": "Kip Ash"})]}
    about = column({"text": "Song • Kip Ash"})
    watched = {
        "navigationEndpoint": {"watchEndpoint": {"videoId": "bcdefghijkl"}},
        "flexColumns": [column({"text": "Tide Song"}), about],
    }
    nameless = link(LUMEN, "ARTIST") | {
        "flexColumns": [
            column({"bold": True}),
            column({"text": "4M monthly audience"}),
        ]
    }
    kind_alone = [column({"text": "Lost Tide"}), column({"text": "Song"})]
    lacking: list[dict[str, Any]] = [
        {},
        {"flexColumns": [{}]},
        nameless,
        song | {"flexColumns": kind_alone},
        {"flexColumns": watched["flexColumns"]},
    ]
    rows = [
        {"musicResponsiveListItemRenderer": row}
        for row in (*lacking, artist, song, video, watched)
    ]
    typed = {"searchSuggestionRenderer": {"suggestion": {"runs": [{"text": "paper"}]}}}
    unknown: dict[str, Any] = {"itemSectionRenderer": {}}
    sections = [{}, {"contents": [typed]}, {"contents": rows}]
    known = [{"searchSuggestionsSectionRenderer": each} for each in sections]
    shelf = {"musicShelfRenderer": {"contents": [typed, *rows]}}
    listed = {"sectionListRenderer": {"contents": [shelf]}}
    shapes = [
        Suggesting({"contents": [unknown, *known]}),
        Suggesting({"contents": [listed]}),
    ]
    expected = (
        [("Kip Ash", "UCkipash"), ("Lumen Vale", LUMEN)],
        [
            client.hit("abcdefghijk", "Paper Moons", None, "Lumen Vale"),
            client.hit("bcdefghijkl", "Tide Song", None, "Kip Ash"),
        ],
    )
    assert [shape.suggestions("paper") for shape in shapes] == [expected, expected]
    assert shapes[0].asked == [("music/get_search_suggestions", {"input": "paper"})]
    assert Suggesting({"trackingParams": "abc"}).suggestions("paper") == ([], [])
    listed_unknown = {"sectionListRenderer": {"contents": [unknown]}}
    with pytest.raises(KeyError, match="no known section: itemSectionRenderer"):
        Suggesting({"contents": [listed_unknown]}).suggestions("paper")
