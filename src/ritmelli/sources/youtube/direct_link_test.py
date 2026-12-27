import http.server
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from yt_dlp.utils import UnavailableVideoError

from ritmelli.sources.youtube import address, attested, client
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


class Sounds(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        sound = f"http://{self.headers['Host']}{self.path}/sound.mp3"
        page = PLAYERS.get(self.path.rpartition("/")[2], "").replace("SOUND", sound)
        if self.path.startswith("/embeds/"):
            page = f'<iframe src="https://www.youtube.com{self.path[7:]}"></iframe>'
        body = (page or self.path.removesuffix("/sound.mp3")).encode()
        first = int((self.headers["Range"] or "bytes=0-")[6:].partition("-")[0])
        self.send_response(206 if first else 200)
        self.send_header("Content-Range", f"bytes {first}-{len(body) - 1}/{len(body)}")
        self.send_header("Content-Type", "text/html" if page else "audio/wav")
        self.send_header("Content-Length", str(len(body) - first))
        self.end_headers()
        self.wfile.write(body[first:][: cuts.pop() if cuts else None])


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


cuts = list[int]()
ID = "UGlrF9o9b-Q"
M4A = f"https://youtu.be/{ID}"
OLD, TUBE = (f"/{site}/{ID * 300}".encode() for site in ("BitChute", "Youtube"))


@pytest.fixture
def one_id(monkeypatch: pytest.MonkeyPatch, site: str) -> None:
    """Two sites that give one id, each with its own sound, and M4A gives it as .m4a."""

    def answer(self: Any, url: str) -> dict[str, str]:
        name = self.ie_key()
        sound = f"{site}{name}/{ID * 300}"
        ext = "m4a" if url == M4A else "webm"
        return {"id": self._match_id(url), "title": name, "url": sound, "ext": ext}

    monkeypatch.setattr(client, "kept_ydls", {})
    for extractor in ("bitchute.BitChuteIE", "youtube.YoutubeIE"):
        monkeypatch.setattr(f"yt_dlp.extractor.{extractor}._real_extract", answer)


def kept(folder: Path) -> dict[str, bytes]:
    files = (each for each in folder.iterdir() if each != attested.place)
    return {each.name: each.read_bytes() for each in files}


def closed(_: float) -> None:
    raise BrokenPipeError("the app closed")


def test_a_song_of_another_site_with_the_id_of_a_video_has_its_own_record_and_file(
    one_id: None, tmp_path: Path
) -> None:
    page, files = "https://www.bitchute.com", dict[str, bytes]()
    asked = [
        (ID, ID),
        (f"{page}/video/{ID}/", f"{ID}~BitChute"),
        (f"{page}/embed/{ID}/", f"{ID}~BitChute"),
        (ID, ID),
    ]
    for link, name in asked:
        assert address.resolve(link)["id"] == name
        saved = download(link, tmp_path, lambda _: None)
        title, sound = ("Youtube", TUBE) if link == ID else ("BitChute", OLD)
        assert saved["hit"] == client.hit(name, title, None, None)
        assert link == ID or saved["file"] == f"{name}.webm"
        files[str(saved["file"])] = sound
        assert kept(tmp_path) == files
    assert len(files) == 3


def test_a_cut_download_of_another_site_or_in_a_folder_of_its_own_goes_on(
    one_id: None, tmp_path: Path
) -> None:
    link = f"https://www.bitchute.com/video/{ID}/"
    cases = [
        (ID, True, f"{ID}.webm", TUBE),
        (link, False, f"{ID}~BitChute.webm.part", OLD),
        (link[:-3], False, f"{ID[:9]}.webm.part", OLD),
    ]
    for target, temporary, part, sound in cases:
        folder, done = tmp_path / part, list[float]()
        with pytest.raises(UnavailableVideoError, match="the app closed"):
            download(target, folder, closed, temporary=temporary)
        assert kept(folder) == {part: sound[:1024]}
        saved = download(target, folder, done.append, temporary=temporary)
        assert done[0] > 0.5
        assert kept(folder) == {str(saved["file"]): sound}
        assert saved["file"] == part.removesuffix(".part")
