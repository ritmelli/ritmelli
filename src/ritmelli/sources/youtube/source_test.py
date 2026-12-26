import io
import json
import sys
from pathlib import Path
from typing import Any, NoReturn

import pytest

from ritmelli.sources import child, youtube
from ritmelli.sources.youtube import address, client, source
from ritmelli.sources.youtube.fakes_test import FakeMusic, plant_music, plant_youtube_dl
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart

VIDEO = "abcdefghijk"
WATCH = f"https://www.youtube.com/watch?v={VIDEO}"
PAPER = client.hit(VIDEO, "Paper Moons", 186.0, "Lumen Vale")
LAZY = ("address", "album", "download", "search", "similar", "songs", "warm")


def asked(op: str, request: dict[str, Any]) -> object:
    return source.ANSWERS[op](request, lambda _: None)


def served(*requests: dict[str, Any]) -> list[dict[str, Any]]:
    out = io.StringIO()
    lines = [f"{json.dumps(each)}\n" for each in requests]
    child.serve(source.ANSWERS, source.said, lines, out)
    return [json.loads(line) for line in out.getvalue().splitlines()]


def offline() -> NoReturn:
    raise ConnectionError("Failed to resolve 'music.youtube.com'")


def unload(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in LAZY:
        monkeypatch.delitem(sys.modules, f"{youtube.__name__}.{name}", raising=False)
        monkeypatch.delattr(youtube, name, raising=False)


def loaded() -> list[str]:
    return [name for name in LAZY if f"{youtube.__name__}.{name}" in sys.modules]


def test_the_resolve_and_the_search_answer_with_the_fields_of_the_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(address, "breaker", address.breaker)
    plant_music(monkeypatch, FakeMusic("visitor-1", {}))
    page = "https://www.youtube.com/results?search_query=paper%20moons"
    videos = [{"id": f"abcdefghij{n}", "title": f"Lumen {n}"} for n in range(4)]
    stream = f"https://media.example/{VIDEO}"
    info = {"url": stream, "id": VIDEO, "extractor_key": "Youtube", "duration": 213}
    plant_youtube_dl(monkeypatch, {WATCH: info, page: {"entries": videos}})
    thumb = f"https://i.ytimg.com/vi/{VIDEO}/mqdefault.jpg"
    answer = {"stream": stream, "id": VIDEO, "duration": 213, "thumb": thumb}
    unnamed = {"title": None, "channel": None}
    assert asked("resolve", {"target": VIDEO}) == answer | unnamed
    assert asked("search", {"text": "paper moons", "count": 2, "start": 1}) == [
        client.hit(f"abcdefghij{n}", f"Lumen {n}", None, None) for n in (1, 2)
    ]


def test_the_channel_is_the_author_youtube_music_gives_or_none_if_it_gives_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    songs = {
        VIDEO: {"videoDetails": {"author": "Lumen Vale"}},
        "bcdefghijkl": {"playabilityStatus": {"status": "ERROR"}},
        "cdefghijklm": ConnectionError("Failed to resolve 'music.youtube.com'"),
    }
    plant_music(monkeypatch, FakeMusic("visitor-1", {"song": songs}))
    targets = [VIDEO, "bcdefghijkl", "cdefghijklm"]
    channels = [asked("channel", {"target": target}) for target in targets]
    assert channels == ["Lumen Vale", None, None]


def test_the_songs_and_the_similar_answer_and_a_link_reaches_the_radio_as_an_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    text = "Paper Moons Lumen Vale"
    track = {
        "videoId": "bcdefghijkl",
        "title": "Glass Tide",
        "length": "3:06",
        "artists": [{"name": "Lumen Vale"}],
        "videoType": "MUSIC_VIDEO_TYPE_ATV",
    }
    answers: dict[str, dict[str, Any]] = {
        "search": {
            text: [
                track | {"resultType": "song", "videoId": video}
                for video in ("bcdefghijkl", "cdefghijklm", "cdefghijkl0")
            ]
        },
        "radio": {
            VIDEO: {
                "tracks": [
                    track,
                    track | {"videoId": "cdefghijkl1", "length": "0:30"},
                    track | {"videoId": "cdefghijkl2", "length": "20:00"},
                ]
            }
        },
    }
    music = FakeMusic("visitor-1", answers)
    plant_music(monkeypatch, music)
    link = f"https://youtu.be/{VIDEO}"
    window = {"shortest": 60.0, "longest": 600.0}
    assert asked("songs", {"text": text, "count": 2}) == [
        client.hit(video, "Glass Tide", None, "Lumen Vale")
        for video in ("bcdefghijkl", "cdefghijklm")
    ]
    assert asked("similar", {"target": link, "count": 50, **window}) == [
        {
            "hit": client.hit("bcdefghijkl", "Glass Tide", 186, "Lumen Vale"),
            "kind": "song",
        }
    ]
    assert music.radios == [{"videoId": VIDEO, "radio": True, "limit": 50}]


def test_the_album_track_and_the_download_answer_with_its_progress(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    track = {
        "videoId": "bcdefghijkl",
        "title": "Paper Moons",
        "artists": [{"name": "Lumen Vale"}],
        "duration_seconds": 234,
        "thumbnails": [],
    }
    plant_music(
        monkeypatch, FakeMusic("visitor-1", {"search": {"Paper Moons": [track]}})
    )
    video = PAPER | {"id": VIDEO, "ext": "webm"}

    def downloads(options: dict[str, Any]) -> dict[str, Any]:
        assert not options.get("nopart")
        status = {"status": "downloading", "downloaded_bytes": 1, "total_bytes": 2}
        options["progress_hooks"][0](status)
        Path(options["outtmpl"] % video).write_bytes(b"audio")
        return video

    plant_youtube_dl(monkeypatch, {WATCH: downloads})
    clip = PAPER | {"duration": 263.0}
    assert asked("album_track", {"hit": clip, "kind": "upload"}) == {
        "ref": "youtube:bcdefghijkl",
        "title": "Paper Moons",
        "artist": "Lumen Vale",
        "cover": None,
        "duration": 234,
    }
    done: list[float] = []
    request = {"target": VIDEO, "folder": str(tmp_path)}
    assert source.ANSWERS["download"](request, done.append) == {
        "file": f"{VIDEO}.webm",
        "hit": PAPER,
    }
    assert done == [0.5]
    assert [path.name for path in tmp_path.iterdir()] == [f"{VIDEO}.webm"]


def test_the_warm_imports_each_module_and_a_failed_warm_keeps_the_child(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    unload(monkeypatch)
    plant_music(monkeypatch, FakeMusic("visitor-1", {}))
    plant_youtube_dl(monkeypatch, {})
    warm = {"id": 1, "op": "warm"}
    assert served(warm) == [{"id": 1, "result": None}]
    assert loaded() == list(LAZY)
    monkeypatch.setattr(client, "Music", offline)
    monkeypatch.setattr(client, "kept_music", None)
    assert served(warm, {"id": 2, "op": "resolve", "target": ""}) == [
        {"id": 1, "result": None},
        {"id": 2, "error": "not a video id or a link", "keep": True},
    ]
    assert capsys.readouterr().err == (
        "warm failed (Failed to resolve 'music.youtube.com')\n"
    )


def test_a_refused_target_loads_nothing_and_it_or_a_video_error_keeps_the_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unload(monkeypatch)
    refused = served(
        {"id": 1, "op": "resolve", "target": "paper moons"},
        {"id": 2, "op": "similar", "target": "https://example.com/a.mp3"},
        {"id": 3, "op": "download", "target": ""},
    )
    assert (refused, loaded()) == (
        [
            {"id": 1, "error": "not a video id or a link", "keep": True},
            {"id": 2, "error": "not a YouTube video id", "keep": True},
            {"id": 3, "error": "not a video id or a link", "keep": True},
        ],
        [],
    )
    unavailable = RuntimeError(f"ERROR: [youtube] {VIDEO}: Video unavailable")
    held = RuntimeError("Video unavailable. Try again later")
    garbled = json.JSONDecodeError("Expecting value", "<html>", 0)
    assert [source.said(error) for error in (unavailable, held, garbled)] == [
        (f"{VIDEO}: Video unavailable", True),
        ("Video unavailable. Try again later", False),
        ("Expecting value: line 1 column 1 (char 0)", False),
    ]
