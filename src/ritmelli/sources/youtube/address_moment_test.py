import time
from types import SimpleNamespace
from typing import Any

import pytest
from yt_dlp.utils import PlaylistEntries

from ritmelli.sources.youtube import address
from ritmelli.sources.youtube.address_test import INFO, STREAM, VIDEO, WATCH
from ritmelli.sources.youtube.address_test import slept as slept
from ritmelli.sources.youtube.download_test import VIDEO as SONG
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart
from ritmelli.sources.youtube.fakes_test import plant_youtube_dl

PLAYLIST = "https://www.youtube.com/playlist?list=PLabcdefghijk"
IDS = ("abcdefghijk", "bcdefghijkl", "cdefghijklm")
VIDEOS = [SONG | {"id": each, "url": f"https://media.example/{each}"} for each in IDS]


def requested(options: dict[str, Any]) -> list[dict[str, Any]]:
    ydl: Any = SimpleNamespace(params=options | {"lazy_playlist": True})
    playlist: Any = {"entries": VIDEOS}
    return [video for _, video in PlaylistEntries(ydl, playlist).get_requested_items()]


def test_the_usual_stream_sleeps_what_is_left_until_youtube_opens_its_audio(
    monkeypatch: pytest.MonkeyPatch, slept: list[float]
) -> None:
    now = [1000.0]

    def asked_for_3_s(_options: dict[str, Any]) -> object:
        now[0] += 3
        return INFO | {"available_at": 1007}

    monkeypatch.setattr(address, "breaker", int(address.TRIP))
    monkeypatch.setattr(address, "clock", lambda: now[0])
    plant_youtube_dl(monkeypatch, {WATCH: asked_for_3_s})
    assert address.resolve(VIDEO)["stream"] == STREAM
    assert slept == [4.0]


def test_a_stream_whose_moment_is_past_answers_at_once(
    monkeypatch: pytest.MonkeyPatch, slept: list[float]
) -> None:
    opened = INFO | {"available_at": int(time.time())}
    plant_youtube_dl(monkeypatch, {WATCH: opened})
    assert address.resolve(VIDEO)["stream"] == STREAM
    assert slept == []


def test_the_stream_of_a_playlist_asks_for_its_first_video_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    videos: list[dict[str, Any]] = []

    def streams(options: dict[str, Any]) -> dict[str, Any]:
        videos.extend(requested(options))
        return {"entries": videos}

    plant_youtube_dl(monkeypatch, {PLAYLIST: streams})
    assert address.resolve(PLAYLIST)["stream"] == "https://media.example/abcdefghijk"
    assert videos == VIDEOS[:1]
