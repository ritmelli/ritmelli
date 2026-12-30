import http.server
import sys
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from ritmelli.sources.youtube import address, client
from ritmelli.sources.youtube.address_test import slept as slept
from ritmelli.sources.youtube.download import download
from ritmelli.sources.youtube.download_test import no_real_priority as no_real_priority
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart
from ritmelli.update.download_test import local_url

PLAYERS = {
    "listen": '<audio src="SOUND"></audio>',
    "playlist": """<script class="wp-playlist-script">
        {"tracks": [{"src": "SOUND"}]}</script>""",
    "mini": """<script>function initializeMiniAudioPlayer(){
        jQuery("a[href*='.mp3']").mb_miniPlayer()}</script><a href="SOUND">Song</a>""",
}
PAGES = PLAYERS | {"live.m3u8": "#EXTM3U\n#EXT-X-TARGETDURATION:5\n#EXTINF:5,\nSOUND\n"}


class Sounds(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        sound = f"http://{self.headers['Host']}{self.path}/sound.mp3"
        page = PAGES.get(self.path.rpartition("/")[2], "").replace("SOUND", sound)
        body = (page or self.path.removesuffix("/sound.mp3")).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html" if page else "audio/wav")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def site() -> Iterator[str]:
    yield from local_url(Sounds, "")


@pytest.mark.timeout(10)
def test_links_that_end_the_same_way_keep_their_own_sound_under_the_stream_id(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, site: str
) -> None:
    monkeypatch.setattr(client, "kept_ydls", {})
    pages = [f"{folder}/{page}" for page in PLAYERS for folder in ("one", "two")]
    places = ("one/audio.wav", "two/audio.wav", "two/audio.wav?take=2", *pages)
    streams = [address.resolve(f"{site}{place}") for place in places]
    saved = [download(f"{site}{place}", tmp_path, lambda _: None) for place in places]
    named = [(str(stream["id"]), str(stream["title"])) for stream in streams]
    hits = [client.hit(video, title, None, None) for video, title in named]
    assert [each["hit"] for each in saved] == hits
    assert len({video for video, _ in named}) == len(places)
    sounds = [(tmp_path / str(each["file"])).read_bytes() for each in saved]
    assert sounds == [f"/{place}".encode() for place in places]


def test_ffmpeg_saves_a_live_stream_as_mp4_with_the_audio_alone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, site: str
) -> None:
    asked: list[list[str]] = []

    def start(command: list[str], **_: object) -> nullcontext[SimpleNamespace]:
        asked.append(command)
        Path(command[-1].removeprefix("file:")).write_bytes(b"audio")
        code = 234 if "mpegts" in command else 0
        return nullcontext(SimpleNamespace(wait=lambda: code))

    monkeypatch.setattr(sys, "executable", str(tmp_path / "ritmelli.exe"))
    ffmpeg = "yt_dlp.postprocessor.ffmpeg.FFmpegPostProcessor"
    monkeypatch.setattr(f"{ffmpeg}._version_cache", {"ffmpeg": "9.0.2"})
    monkeypatch.setattr("yt_dlp.downloader.external.Popen", start)
    link = f"{site}live.m3u8"
    saved = download(link, tmp_path, lambda _: None)
    assert (tmp_path / str(saved["file"])).read_bytes() == b"audio"
    [command] = asked
    assert command[command.index(link) + 1 : -1] == ["-c", "copy", "-f", "mp4", "-vn"]
