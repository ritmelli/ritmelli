import http.server
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from yt_dlp import YoutubeDL
from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import DownloadError, ExtractorError

from ritmelli.sources.youtube import client
from ritmelli.sources.youtube.download import download
from ritmelli.sources.youtube.download_test import no_real_priority as no_real_priority
from ritmelli.sources.youtube.fakes_test import FakeMusic, plant_music
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart
from ritmelli.update.download_test import local_url

ID = "UGlrF9o9b-Q"
MIRROR = f"https://yewtu.be/watch?v={ID}"
ELSEWHERE = f"https://www.bitchute.com/video/{ID}/"
OWN = f"{ID}.youtube.webm"
SOUND = b"Youtube" * 1000


class Sounds(http.server.BaseHTTPRequestHandler):
    drops = False

    def do_GET(self) -> None:
        sound = self.path.removeprefix("/").encode() * 1000
        self.send_response(200)
        self.send_header("Content-Length", str(len(sound)))
        self.end_headers()
        self.wfile.write(sound[:3000])
        if not self.drops:
            self.wfile.write(sound[3000:])


class Site(InfoExtractor):
    def __init__(self, sounds: str) -> None:
        super().__init__()
        self.sounds = sounds

    def _real_extract(self, url: str) -> Any:
        site = self.ie_key()
        sound = {"url": f"{self.sounds}{site}", "ext": "webm", "vcodec": "none"}
        return {"id": self._match_id(url), "title": site, **sound}


class YoutubeIE(Site):
    _VALID_URL = r"https://(?:www\.youtube\.com|yewtu\.be)/watch\?v=(?P<id>[\w-]+)"
    refuses = False
    live = False

    def _real_extract(self, url: str) -> Any:
        if self.refuses and not self.get_param("extractor_args"):
            raise ExtractorError("Sign in to confirm you're not a bot", expected=True)
        return super()._real_extract(url) | {"is_live": self.live}


class BitChuteIE(Site):
    _VALID_URL = r"https://www\.bitchute\.com/video/(?P<id>[\w-]+)"


@pytest.fixture
def sounds() -> Iterator[str]:
    yield from local_url(Sounds, "")


@pytest.fixture
def library(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, sounds: str) -> Path:
    def with_the_sites(chosen: Any) -> YoutubeDL:
        ydl = YoutubeDL(chosen)
        for site in (YoutubeIE, BitChuteIE):
            ydl.add_info_extractor(site(sounds))
        return ydl

    monkeypatch.setattr(client, "YoutubeDL", with_the_sites)
    return tmp_path


def saved(target: str, library: Path, temporary: bool = False) -> dict[str, object]:
    return download(target, library, lambda _: None, temporary=temporary)


def files(library: Path) -> dict[str, bytes]:
    return {each.name: each.read_bytes() for each in library.iterdir()}


def test_a_video_refused_once_gets_its_own_sound_beside_what_another_site_left(
    library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(YoutubeIE, "refuses", True)
    plant_music(monkeypatch, FakeMusic("visitor-1", {"song": {ID: {}}}))
    left = {f"{ID}.webm": b"whole", f"{ID}.webm.part": b"first part"}
    for name, sound in left.items():
        (library / name).write_bytes(sound)
    hit = client.hit(ID, "Youtube", None, None)
    assert saved(ID, library) == {"file": OWN, "hit": hit}
    assert files(library) == left | {OWN: SOUND}


def test_a_video_of_another_site_with_the_same_id_has_its_own_record_and_file(
    library: Path,
) -> None:
    saved(ID, library)
    named = f"{ID}~BitChute"
    hit = client.hit(named, "BitChute", None, None)
    assert saved(ELSEWHERE, library) == {"file": f"{named}.webm", "hit": hit}
    assert files(library) == {OWN: SOUND, f"{named}.webm": b"BitChute" * 1000}


def test_a_temporary_download_keeps_the_name_that_the_app_opens(library: Path) -> None:
    assert saved(ID, library, temporary=True)["file"] == f"{ID}.webm"
    assert files(library) == {f"{ID}.webm": SOUND}


def test_two_downloads_of_one_video_at_once_end_whole_and_the_first_file_stays(
    library: Path,
) -> None:
    ended: list[tuple[object, int]] = []

    def meanwhile(_: float) -> None:
        if not ended:
            file = saved(MIRROR, library)["file"]
            ended.append((file, (library / OWN).stat().st_ino))

    assert download(ID, library, meanwhile)["file"] == OWN
    assert ended == [(OWN, (library / OWN).stat().st_ino)]
    assert files(library) == {OWN: SOUND}


def test_a_download_that_drops_leaves_no_file_and_the_next_one_gets_it_whole(
    library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Sounds, "drops", True)
    with pytest.raises(DownloadError, match="3000 bytes read"):
        saved(ID, library)
    assert files(library) == {}
    monkeypatch.setattr(Sounds, "drops", False)
    saved(ID, library)
    assert files(library) == {OWN: SOUND}


def test_a_live_stream_leaves_nothing_until_a_save_records_it_in_its_own_file(
    library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(YoutubeIE, "live", True)
    assert saved(ID, library) == {"endless": True}
    assert files(library) == {}
    assert download(ID, library, lambda _: None, endless=True)["file"] == OWN
    assert files(library) == {OWN: SOUND}
