import http.server
from collections.abc import Iterator
from pathlib import Path

import pytest

from ritmelli.sources.youtube import address, client
from ritmelli.sources.youtube.address_test import slept as slept
from ritmelli.sources.youtube.download import download
from ritmelli.sources.youtube.download_test import no_real_priority as no_real_priority
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart
from ritmelli.update.download_test import local_url


class Sounds(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        sound = self.path.encode()
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(sound)))
        self.end_headers()
        self.wfile.write(sound)


@pytest.fixture
def site() -> Iterator[str]:
    yield from local_url(Sounds, "")


@pytest.mark.timeout(5)
def test_direct_links_with_one_file_name_keep_their_own_sound_under_the_stream_id(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, site: str
) -> None:
    monkeypatch.setattr(client, "kept_ydls", {})
    places = ("one/audio.wav", "two/audio.wav", "two/audio.wav?take=2")
    streams = [str(address.resolve(f"{site}{place}")["id"]) for place in places]
    saved = [download(f"{site}{place}", tmp_path, lambda _: None) for place in places]
    hits = [client.hit(stream, "audio", None, None) for stream in streams]
    assert [each["hit"] for each in saved] == hits
    assert len({*streams}) == len(places)
    sounds = [(tmp_path / str(each["file"])).read_bytes() for each in saved]
    assert sounds == [f"/{place}".encode() for place in places]
