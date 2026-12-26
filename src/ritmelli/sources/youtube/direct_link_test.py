import http.server
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from yt_dlp.downloader.http import HttpFD
from yt_dlp.utils import UnavailableVideoError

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


class Sounds(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        sound = f"http://{self.headers['Host']}{self.path}/sound.mp3"
        page = PLAYERS.get(self.path.rpartition("/")[2], "").replace("SOUND", sound)
        body = (page or self.path.removesuffix("/sound.mp3")).encode()
        asked = self.headers["Range"] or "bytes=0-"
        first = int(asked.removeprefix("bytes=").partition("-")[0])
        self.send_response(206 if first else 200)
        self.send_header("Content-Range", f"bytes {first}-{len(body) - 1}/{len(body)}")
        self.send_header("Content-Type", "text/html" if page else "audio/wav")
        self.send_header("Content-Length", str(len(body) - first))
        self.end_headers()
        self.wfile.write(body[first:])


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


type Files = dict[str, bytes]

ID = "UGlrF9o9b-Q"
WHOLE = {name: f"/{name}/{ID[:9] * 300}".encode() for name in ("Youtube", "BitChute")}
OLD = WHOLE["BitChute"]


@pytest.fixture
def one_id(monkeypatch: pytest.MonkeyPatch, site: str) -> None:
    """Two sites that give one id, each with its own sound. Two ids that start with the
    same nine characters have one sound."""

    def answer(self: Any, url: str) -> dict[str, str]:
        video = self._match_id(url)
        sound = f"{site}{self.ie_key()}/{video[:9] * 300}"
        return {"id": video, "title": self.ie_key(), "url": sound, "ext": "webm"}

    monkeypatch.setattr(client, "kept_ydls", {})
    for extractor in ("bitchute.BitChuteIE", "youtube.YoutubeIE"):
        monkeypatch.setattr(f"yt_dlp.extractor.{extractor}._real_extract", answer)


def kept(folder: Path) -> Files:
    return {each.name: each.read_bytes() for each in folder.iterdir()}


@pytest.mark.timeout(10)
def test_a_video_of_youtube_has_no_byte_of_a_file_that_was_in_the_folder(
    one_id: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    replace = os.replace

    def at_one_time(part: str, whole: str) -> None:
        replace(part, whole)
        os.utime(whole, (1, 1))

    monkeypatch.setattr(os, "replace", at_one_time)
    left: list[tuple[str, Files]] = [
        (ID, {}),
        (ID, {f"{ID}~BitChute.webm": OLD, "bcdefghijkl.webm.part": OLD[:9]}),
        (f"{ID}~2", {f"{ID}.webm": OLD}),
        (f"{ID}~2", {f"{ID}.webm": bytes(len(WHOLE["Youtube"]))}),
        (f"{ID}~2", {f"{ID}.webm": b"", f"{ID}~3.webm": OLD}),
        (f"{ID}~2", {f"{ID}.webm.part": OLD[:900]}),
        (f"{ID}~2", {f"{ID}.webm.part": OLD[:900], f"{ID}.taken": b""}),
        (f"{ID}~2", {f"{ID}.webm.ytdl": b"{}", f"{ID}.webm.part-Frag1": OLD}),
        (f"{ID}~3", {f"{ID}.mp4": OLD * 2, f"{ID}~2.webm.part": OLD[:9]}),
    ]
    for number, (name, files) in enumerate(left):
        folder = tmp_path / str(number) / "library"
        if files:
            folder.mkdir(parents=True)
        for old, data in files.items():
            (folder / old).write_bytes(data)
            os.utime(folder / old, (1, 1))
        saved = download(ID, folder, lambda _: None)
        assert saved["file"] == f"{name}.webm"
        assert saved["hit"] == client.hit(ID, "Youtube", None, None)
        assert kept(folder) == files | {f"{name}.webm": WHOLE["Youtube"]}


@pytest.mark.timeout(10)
def test_a_song_of_another_site_with_the_id_of_a_video_has_its_own_record_and_file(
    one_id: None, tmp_path: Path
) -> None:
    folder, page = tmp_path / "library", "https://www.bitchute.com"
    asked = [
        (f"{page}/video/{ID}/", f"{ID}~BitChute"),
        (ID, ID),
        (f"{page}/embed/{ID}/", f"{ID}~BitChute"),
        (ID, ID),
        (f"{page}/video/{ID[:10]}/", ID[:10]),
        (f"{page}/video/{ID[:9]}/", ID[:9]),
    ]
    for link, name in asked:
        assert address.resolve(link)["id"] == name
        saved = download(link, folder, lambda _: None)
        title = "Youtube" if link == ID else "BitChute"
        hit = client.hit(name, title, None, None)
        assert saved == {"file": f"{name}.webm", "hit": hit}
        assert (folder / f"{name}.webm").read_bytes() == WHOLE[title]
    assert set(kept(folder)) == {f"{name}.webm" for _, name in asked}


def closed(_: float) -> None:
    raise BrokenPipeError("the app closed")


@pytest.mark.timeout(10)
def test_a_cut_download_of_youtube_leaves_no_file_unless_it_has_its_own_folder(
    one_id: None, tmp_path: Path
) -> None:
    link = f"https://www.bitchute.com/video/{ID}/"
    old, start = {f"{ID}.webm": OLD}, WHOLE["Youtube"][:1024]
    cases: list[tuple[str, str, bool, Files, Files]] = [
        (ID, "Youtube", False, old, old),
        (ID, "Youtube", True, {}, {f"{ID}.webm": start}),
        (link, "BitChute", False, {}, {f"{ID}~BitChute.webm.part": OLD[:1024]}),
    ]
    for number, (target, name, temporary, before, left) in enumerate(cases):
        folder = tmp_path / str(number)
        folder.mkdir()
        for file, data in before.items():
            (folder / file).write_bytes(data)
        with pytest.raises(UnavailableVideoError, match="the app closed"):
            download(target, folder, closed, temporary=temporary)
        assert kept(folder) == left
        done: list[float] = []
        saved = download(target, folder, done.append, temporary=temporary)
        assert (done[0] > 0.5) is (left != before)
        assert kept(folder) == before | {str(saved["file"]): WHOLE[name]}


@pytest.mark.timeout(10)
def test_a_file_windows_does_not_let_go_of_loses_no_error_and_no_download(
    one_id: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def held(_: Path) -> None:
        raise PermissionError("the file is open in another process")

    download(ID, tmp_path, lambda _: None)
    monkeypatch.setattr(Path, "unlink", held)
    assert download(ID, tmp_path, lambda _: None)["file"] == f"{ID}~2.webm"
    with pytest.raises(UnavailableVideoError, match="the app closed"):
        download(ID, tmp_path, closed)


@pytest.mark.timeout(10)
def test_a_download_that_fails_leaves_the_file_of_another_one_of_the_same_video(
    one_id: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    real = HttpFD.real_download
    saved: list[object] = []

    def after_another(self: Any, filename: str, info: Any) -> Any:
        monkeypatch.setattr(HttpFD, "real_download", real)
        saved.append(download(ID, tmp_path, lambda _: None)["file"])
        return real(self, filename, info)

    monkeypatch.setattr(HttpFD, "real_download", after_another)
    with pytest.raises(UnavailableVideoError, match="the app closed"):
        download(ID, tmp_path, closed)
    assert saved == [f"{ID}~2.webm"]
    assert kept(tmp_path) == {f"{ID}~2.webm": WHOLE["Youtube"]}
