import http.server
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from ritmelli.sources.youtube import client, source
from ritmelli.sources.youtube.download import EndlessPP
from ritmelli.sources.youtube.download_test import no_real_priority as no_real_priority
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart
from ritmelli.update.download_test import local_url

LIVE = "#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXTINF:6,\nsong.mp3\n"
LISTS = {"/live.m3u8": LIVE, "/ended.m3u8": f"{LIVE}#EXT-X-ENDLIST\n"}


class Sources(http.server.BaseHTTPRequestHandler):
    """Tells a size only to the request that yt-dlp downloads with, uncompressed."""

    def do_GET(self) -> None:
        body, asked = LISTS.get(self.path, "audio").encode(), self.headers
        self.send_response(200)
        self.send_header("Content-Type", "audio/mpeg")
        if asked["Accept-Encoding"] == "identity" and "Referer" in asked:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def site() -> Iterator[str]:
    yield from local_url(Sources, "")


@pytest.mark.parametrize(
    ("name", "ends"), [("radio", False), ("live.m3u8", False), ("ended.m3u8", True)]
)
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
    assert len([*tmp_path.iterdir()]) == 1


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
    end.run({"url": f"{site}song.mp3", "http_headers": {"Referer": site}, **tells})
    assert end.skipped == ydl.params.get("skip_download") == skipped
