import ctypes
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from ritmelli.sources.youtube import client, source
from ritmelli.sources.youtube.download import download
from ritmelli.sources.youtube.fakes_test import plant_youtube_dl

WATCH = "https://www.youtube.com/watch?v=abcdefghijk"
VIDEO = {
    "id": "abcdefghijk",
    "title": "Paper Moons",
    "duration": 186.0,
    "channel": None,
    "uploader": "Lumen Vale",
    "ext": "webm",
}
HANDLE = 44


def test_only_its_webm_reports(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    done: list[float] = []

    def downloads(options: dict[str, Any]) -> dict[str, Any]:
        assert options["nopart"]
        check = options["match_filter"]
        assert check(VIDEO) is None and check(VIDEO | {"is_live": True})
        assert check(VIDEO | {"duration": None})
        partial = {"status": "downloading", "downloaded_bytes": 1, "total_bytes": 2}
        progress = options["progress_hooks"][0]
        progress(partial)
        for change in ({"ext": "m4a"}, {"id": "bbbbbbbbbbb"}):
            progress(partial | {"info_dict": VIDEO | change})
        assert not done
        with Path(options["outtmpl"] % VIDEO).open("wb"):
            progress(partial | {"info_dict": VIDEO, "total_bytes": None})
            progress(partial | {"info_dict": VIDEO})
            assert done == [0.0, 0.5]
        return VIDEO

    made = plant_youtube_dl(monkeypatch, {WATCH: downloads})
    request = {"target": VIDEO["id"], "folder": str(tmp_path), "temporary": True}
    source.ANSWERS["download"](request, done.append)
    assert made[0].downloaded == [WATCH]


@pytest.fixture(autouse=True)
def no_real_priority(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "platform", "linux")


def test_the_progress_of_a_download_with_a_size_and_the_first_video_of_a_list(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    listed = "https://www.youtube.com/playlist?list=PLabcdefghijk"
    video = VIDEO | {"channel": "Lumen Vale", "uploader": "Lumen Vale Topic"}
    statuses = [
        {"status": "downloading", "downloaded_bytes": 1, "total_bytes": 4},
        {"status": "downloading", "downloaded_bytes": 3, "total_bytes_estimate": 4},
        {"status": "downloading", "downloaded_bytes": 2},
        {"status": "finished", "downloaded_bytes": 4, "total_bytes": 4},
    ]

    def downloads(options: dict[str, Any]) -> dict[str, Any]:
        for status in statuses:
            options["progress_hooks"][0](status)
        (tmp_path / "abcdefghijk.webm").write_bytes(b"audio")
        return {"entries": [video]}

    plant_youtube_dl(monkeypatch, {listed: downloads})
    done: list[float] = []
    hit = download(listed, tmp_path, done.append)["hit"]
    assert hit == client.hit("abcdefghijk", "Paper Moons", 186.0, "Lumen Vale")
    assert done == [0.25, 0.75]


def test_the_audio_lands_in_the_folder_and_the_file_is_its_bare_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def downloads(options: dict[str, Any]) -> dict[str, Any]:
        Path(options["outtmpl"] % VIDEO).write_bytes(b"audio")
        return VIDEO

    made = plant_youtube_dl(monkeypatch, {WATCH: downloads})
    done: list[float] = []
    assert download("abcdefghijk", tmp_path, done.append) == {
        "file": "abcdefghijk.webm",
        "hit": client.hit("abcdefghijk", "Paper Moons", 186.0, "Lumen Vale"),
    }
    [fake] = made
    chosen = {
        key: value for key, value in fake.options.items() if key != "progress_hooks"
    }
    assert chosen == client.options() | {
        "noplaylist": True,
        "playlist_items": "1",
        "noprogress": True,
        "format": "bestaudio/best",
        "outtmpl": str(tmp_path / "%(id)s.%(ext)s"),
        "compat_opts": set[str](),
    }
    assert fake.downloaded == [WATCH]


def test_a_download_that_leaves_no_audio_file_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    plant_youtube_dl(monkeypatch, {WATCH: VIDEO})
    done: list[float] = []
    with pytest.raises(RuntimeError, match="finished without an audio file"):
        download("abcdefghijk", tmp_path, done.append)


@pytest.mark.parametrize(
    ("platform", "asked"), [("win32", [(HANDLE, 0x00004000)]), ("linux", [])]
)
def test_on_windows_the_download_leaves_the_processor_to_the_sound(
    platform: str,
    asked: list[tuple[int, int]],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    calls: list[tuple[int | None, int]] = []

    class Kernel:
        def GetCurrentProcess(self) -> int:
            return HANDLE

        def SetPriorityClass(self, process: ctypes.c_void_p, priority: int) -> None:
            calls.append((process.value, priority))

    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(
        ctypes, "windll", SimpleNamespace(kernel32=Kernel()), raising=False
    )
    plant_youtube_dl(monkeypatch, {WATCH: RuntimeError("Video unavailable")})
    done: list[float] = []
    with pytest.raises(RuntimeError, match="Video unavailable"):
        download("abcdefghijk", tmp_path, done.append)
    assert calls == asked
