import http.server
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from ritmelli.sources.youtube import address, client, source
from ritmelli.sources.youtube.address_test import slept as slept
from ritmelli.sources.youtube.download import EndlessPP, download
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
LIVE = "#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXTINF:6,\nsong.mp3\n"
LISTS = {"live.m3u8": LIVE, "ended.m3u8": f"{LIVE}#EXT-X-ENDLIST\n"}


class Sounds(http.server.BaseHTTPRequestHandler):
    """The radio tells a size only to an uncompressed request with the headers given."""

    def do_GET(self) -> None:
        sound = f"http://{self.headers['Host']}{self.path}/sound.mp3"
        page = PLAYERS.get(self.path.rpartition("/")[2], "").replace("SOUND", sound)
        text = LISTS.get(self.path.rpartition("/")[2], page)
        body = (text or self.path.removesuffix("/sound.mp3")).encode()
        whole = self.headers["Accept-Encoding"] == "identity"
        self.send_response(200)
        self.send_header("Content-Type", "text/html" if page else "audio/wav")
        if self.path != "/radio" or (whole and "Referer" in self.headers):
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


@pytest.mark.parametrize(("name", "ends"), [("radio", False), ("ended.m3u8", True)])
def test_a_source_with_no_known_end_leaves_no_file_unless_the_request_is_endless(
    name: str, ends: bool, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, site: str
) -> None:
    def written(_ydl: object, file: str, _info: object) -> tuple[bool, bool]:
        Path(file).write_bytes(b"audio")
        return True, False

    monkeypatch.setattr(client.YoutubeDL, "dl", written)
    asked = {"target": f"{site}{name}", "folder": str(tmp_path)}
    skipped = source.ANSWERS["download"](asked, lambda _: None) == {"endless": True}
    assert (skipped, len([*tmp_path.iterdir()])) == (not ends, int(ends))
    source.ANSWERS["download"](asked | {"endless": True}, lambda _: None)
    live = {"target": f"{site}v=abcdefghijk/live.m3u8", "temporary": True}
    answer = source.ANSWERS["download"](asked | live, lambda _: None)
    assert (answer, len([*tmp_path.iterdir()])) == ({"endless": True}, 1)


@pytest.mark.parametrize(
    ("tells", "skipped"),
    [
        ({"protocol": "https", "is_live": True, "duration": 9.0}, True),
        ({"protocol": "m3u8_native"}, True),
        ({"protocol": "https"}, False),
    ],
)
def test_the_end_comes_from_the_live_mark_the_duration_or_the_size_of_a_file(
    tells: dict[str, Any], skipped: bool, site: str
) -> None:
    ydl = client.YoutubeDL({"quiet": True})
    end = EndlessPP(ydl)
    end.run({"url": f"{site}radio", "http_headers": {"Referer": site}, **tells})
    assert end.skipped == ydl.params.get("skip_download") == skipped
