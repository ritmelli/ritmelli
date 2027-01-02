import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from ritmelli.sources.youtube.direct_link_test import site as site
from ritmelli.sources.youtube.download import download
from ritmelli.sources.youtube.download_test import no_real_priority as no_real_priority
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart


def test_ffmpeg_saves_a_live_stream_as_mp4_with_the_audio_alone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, site: str
) -> None:
    asked: list[list[str]] = []

    def start(command: list[str], **_: object) -> nullcontext[SimpleNamespace]:
        asked.append(command)
        Path(command[-1].removeprefix("file:")).write_bytes(b"audio")
        return nullcontext(SimpleNamespace(wait=lambda: 0))

    monkeypatch.setattr(sys, "executable", str(tmp_path / "ritmelli.exe"))
    ffmpeg = "yt_dlp.postprocessor.ffmpeg.FFmpegPostProcessor"
    monkeypatch.setattr(f"{ffmpeg}._version_cache", {"ffmpeg": "9.0.2"})
    monkeypatch.setattr("yt_dlp.downloader.external.Popen", start)
    link = f"{site}live.m3u8"
    download(link, tmp_path, lambda _: None, endless=True)
    [command] = asked
    assert command[command.index(link) + 1 : -1] == ["-c", "copy", "-f", "mp4", "-vn"]
