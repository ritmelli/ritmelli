from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from yt_dlp.utils import PlaylistEntries

from ritmelli.sources.youtube import address, client
from ritmelli.sources.youtube.address_test import slept as slept
from ritmelli.sources.youtube.download import download
from ritmelli.sources.youtube.download_test import VIDEO
from ritmelli.sources.youtube.download_test import no_real_priority as no_real_priority
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart
from ritmelli.sources.youtube.fakes_test import plant_youtube_dl

PLAYLIST = "https://www.youtube.com/playlist?list=PLabcdefghijk"
IDS = ("abcdefghijk", "bcdefghijkl", "cdefghijklm")
VIDEOS = [VIDEO | {"id": each, "url": f"https://media.example/{each}"} for each in IDS]


def asked(options: dict[str, Any]) -> list[dict[str, Any]]:
    ydl: Any = SimpleNamespace(params=options | {"lazy_playlist": True})
    playlist: Any = {"entries": VIDEOS}
    return [video for _, video in PlaylistEntries(ydl, playlist).get_requested_items()]


def test_the_download_of_a_playlist_leaves_the_file_of_its_first_video_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def downloads(options: dict[str, Any]) -> dict[str, Any]:
        videos = asked(options)
        for video in videos:
            Path(options["outtmpl"] % video).write_bytes(b"audio")
        return {"entries": videos}

    plant_youtube_dl(monkeypatch, {PLAYLIST: downloads})
    assert download(PLAYLIST, tmp_path, lambda _: None) == {
        "file": "abcdefghijk.webm",
        "hit": client.hit("abcdefghijk", "Paper Moons", 186.0, "Lumen Vale"),
    }
    assert [left.name for left in tmp_path.iterdir()] == ["abcdefghijk.webm"]


def test_the_stream_of_a_playlist_asks_for_its_first_video_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    videos: list[dict[str, Any]] = []

    def streams(options: dict[str, Any]) -> dict[str, Any]:
        videos.extend(asked(options))
        return {"entries": videos}

    plant_youtube_dl(monkeypatch, {PLAYLIST: streams})
    assert address.resolve(PLAYLIST)["stream"] == "https://media.example/abcdefghijk"
    assert videos == VIDEOS[:1]
