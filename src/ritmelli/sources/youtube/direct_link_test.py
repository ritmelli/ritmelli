import http.server
import itertools
import os
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, ClassVar

import pytest
from yt_dlp.downloader.http import HttpFD
from yt_dlp.utils import DownloadError, UnavailableVideoError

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
    cut: ClassVar[list[int]] = []

    def do_GET(self) -> None:
        sound = f"http://{self.headers['Host']}{self.path}/sound.mp3"
        page = PLAYERS.get(self.path.rpartition("/")[2], "").replace("SOUND", sound)
        if self.path.startswith("/embeds/"):
            page = f'<iframe src="https://www.youtube.com{self.path[7:]}"></iframe>'
        body = (page or self.path.removesuffix("/sound.mp3")).encode()
        asked = self.headers["Range"] or "bytes=0-"
        first = int(asked.removeprefix("bytes=").partition("-")[0])
        self.send_response(206 if first else 200)
        self.send_header("Content-Range", f"bytes {first}-{len(body) - 1}/{len(body)}")
        self.send_header("Content-Type", "text/html" if page else "audio/wav")
        self.send_header("Content-Length", str(len(body) - first))
        self.end_headers()
        self.wfile.write(body[first:][: Sounds.cut.pop() if Sounds.cut else None])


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
TUBE = WHOLE["Youtube"]
M4A = f"{ID[:9]}_4"
LONG = TUBE + ID[:9].encode() * 300


@pytest.fixture
def one_id(monkeypatch: pytest.MonkeyPatch, site: str) -> None:
    """Two sites that give one id, each with its own sound. Two ids that start with the
    same nine characters have one sound, twice as long in M4A. Each file is whole a
    quarter of a second after the one before, and a folder lists its files by name."""
    replace, clock = os.replace, itertools.count(100, 0.25)
    listed = Path.glob

    def answer(self: Any, url: str) -> dict[str, str]:
        video = self._match_id(url)
        times, ext = (600, "m4a") if video == M4A else (300, "webm")
        sound = f"{site}{self.ie_key()}/{video[:9] * times}"
        return {"id": video, "title": self.ie_key(), "url": sound, "ext": ext}

    def later(part: str, whole: str) -> None:
        replace(part, whole)
        os.utime(whole, (1, next(clock)))

    def by_name(folder: Path, pattern: str) -> list[Path]:
        return sorted(listed(folder, pattern))

    monkeypatch.setattr(os, "replace", later)
    monkeypatch.setattr(Path, "glob", by_name)
    monkeypatch.setattr(client, "kept_ydls", {})
    for extractor in ("bitchute.BitChuteIE", "youtube.YoutubeIE"):
        monkeypatch.setattr(f"yt_dlp.extractor.{extractor}._real_extract", answer)


def kept(folder: Path) -> Files:
    return {each.name: each.read_bytes() for each in folder.iterdir()}


@pytest.mark.timeout(30)
def test_a_video_of_youtube_has_no_byte_of_a_file_that_was_in_the_folder(
    one_id: None, site: str, tmp_path: Path
) -> None:
    left: list[tuple[str, Files]] = [
        (f"{ID}.webm", {}),
        (f"{ID}.webm", {f"{ID[:10]}R.webm": TUBE}),
        (f"{ID}~2.webm", {f"{ID}.webm": OLD}),
        (f"{ID}~2.webm", {f"{ID}.webm": bytes(len(TUBE))}),
        (f"{ID}~2.webm", {f"{ID}.webm": TUBE[:-1] + b"?"}),
        (f"{ID}~2.webm", {f"{ID}.webm": b"?" + TUBE[1:]}),
        (f"{ID}~2.webm", {f"{ID}.webm": TUBE[:999] + b"?" + TUBE[1000:]}),
        (f"{M4A}~2.m4a", {f"{M4A}.m4a": LONG[:-1] + b"?"}),
        (f"{ID}~2.webm", {f"{ID}.webm": b"", f"{ID}~3.webm": OLD}),
        (f"{ID}~2.webm", {f"{ID}.webm.part": OLD[:900]}),
        (f"{ID}~2.webm", {f"{ID}.webm.part": TUBE}),
        (f"{ID}~2.webm", {f"{ID}.webm.part": OLD[:900], f"{ID}.taken": b""}),
        (f"{ID}~2.webm", {f"{ID}.webm.ytdl": b"{}", f"{ID}.webm.part-Frag1": OLD}),
        (f"{ID}~3.webm", {f"{ID}.webm.ytdl": b"{}", f"{ID}~2.webm.part-Frag1": OLD}),
        (f"{ID}~3.webm", {f"{ID}.mp4": OLD * 2, f"{ID}~2.webm.part": OLD[:9]}),
        (f"{ID}~2.webm", {f"{ID}~2.webm": TUBE}),
        (f"{ID}~3.webm", {f"{ID}~3.webm": TUBE, f"{ID}~2.webm": TUBE}),
        (f"{ID}~4.webm", {f"{ID}{each}.webm": OLD for each in ("", "~2", "~3")}),
    ]
    for number, (name, files) in enumerate(left):
        folder, video = tmp_path / str(number) / "library", name[:11]
        time_of_the_new_one = 100 + number / 2
        if files:
            folder.mkdir(parents=True)
        for at, (old, data) in enumerate(files.items()):
            (folder / old).write_bytes(data)
            os.utime(folder / old, (1, at if any(data) else time_of_the_new_one))
        pages = (f"https://www.youtube.com/live/{video}", f"{site}embeds/embed/{video}")
        times: set[float] = set()
        for link in (video, pages[number % 8 // 7]):
            saved = download(link, folder, lambda _: None)
            assert saved["file"] == name
            assert saved["hit"] == client.hit(video, "Youtube", None, None)
            assert kept(folder) == files | {name: LONG if video == M4A else TUBE}
            times.add((folder / name).stat().st_mtime)
        assert len(times) == 1


def test_a_song_of_another_site_with_the_id_of_a_video_has_its_own_record_and_file(
    one_id: None, tmp_path: Path
) -> None:
    folder, page = tmp_path / "library", "https://www.bitchute.com"
    asked = [
        (f"{page}/video/{ID}/", f"{ID}~BitChute"),
        (ID, ID),
        (f"{page}/embed/{ID}/", f"{ID}~BitChute"),
        (ID, ID),
        (f"{page}/video/{ID}/?from=youtu.be", f"{ID}~BitChute"),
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


def test_a_cut_download_of_youtube_leaves_no_file_unless_it_has_its_own_folder(
    one_id: None, tmp_path: Path
) -> None:
    def closed_in_parts(done: float) -> None:
        for part in [*tmp_path.rglob(f"{ID}~2.webm.part")]:
            part.with_suffix(".ytdl").touch()
            part.with_suffix(".part-Frag1").touch()
        closed(done)

    link = f"https://www.bitchute.com/video/{ID}/"
    old, start = {f"{ID}.webm": OLD}, WHOLE["Youtube"][:1024]
    others = {f"{ID}~BitChute.webm.part": OLD[:9], f"{ID}~3.taken": b""}
    cases: list[tuple[str, str, bool, Files, Files]] = [
        (ID, "Youtube", False, old, old),
        (ID, "Youtube", False, others, others),
        (ID, "Youtube", True, {}, {f"{ID}.webm": start}),
        (link, "BitChute", False, {}, {f"{ID}~BitChute.webm.part": OLD[:1024]}),
    ]
    ends: list[tuple[type[Exception], Callable[[float], None], list[int]]] = [
        (UnavailableVideoError, closed, []),
        (UnavailableVideoError, closed_in_parts, []),
        (DownloadError, lambda _: None, [1500]),
    ]
    for number, (error, progress, cut) in enumerate(ends):
        for target, name, temporary, before, left in cases:
            folder = tmp_path / f"{number}{name}{temporary}{len(before)}"
            folder.mkdir()
            for file, data in before.items():
                (folder / file).write_bytes(data)
            Sounds.cut.extend(cut)
            with pytest.raises(error, match=r"the app closed|bytes read"):
                download(target, folder, progress, temporary=temporary)
            assert kept(folder) == left
            done: list[float] = []
            saved = download(target, folder, done.append, temporary=temporary)
            assert (done[0] > 0.5) is (left != before)
            assert kept(folder) == before | {str(saved["file"]): WHOLE[name]}


def test_a_file_windows_does_not_let_go_of_loses_no_error_and_no_download(
    one_id: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    unlink, ends = Path.unlink, [""]

    def held(file: Path, **_: bool) -> None:
        if file.name.endswith(ends[-1]):
            raise PermissionError("the file is open in another process")
        unlink(file)

    download(ID, tmp_path, lambda _: None)
    monkeypatch.setattr(Path, "unlink", held)
    assert download(ID, tmp_path, lambda _: None)["file"] == f"{ID}~2.webm"
    with pytest.raises(UnavailableVideoError, match="the app closed"):
        download(ID, tmp_path, closed)
    for end in (".part", ".taken"):
        ends.append(end)
        with pytest.raises(UnavailableVideoError, match="the app closed"):
            download(ID, tmp_path / end, closed)
        assert [each.suffix for each in (tmp_path / end).iterdir()] == [end]
    monkeypatch.setattr(Path, "touch", held)
    with pytest.raises(PermissionError, match="the file is open"):
        download(ID, tmp_path / "closed to the app", lambda _: None)


def test_two_downloads_of_one_video_at_once_leave_one_whole_file_also_if_one_fails(
    one_id: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    real, touch, unlink = HttpFD.real_download, Path.touch, Path.unlink
    saved: list[object] = []

    def after_another(self: Any, filename: str, info: Any) -> Any:
        monkeypatch.setattr(HttpFD, "real_download", real)
        saved.append(download(ID, Path(filename).parent, lambda _: None)["file"])
        return real(self, filename, info)

    monkeypatch.setattr(HttpFD, "real_download", after_another)
    with pytest.raises(UnavailableVideoError, match="the app closed"):
        download(ID, tmp_path, closed)
    assert saved == [f"{ID}~2.webm"]
    assert kept(tmp_path) == {f"{ID}~2.webm": WHOLE["Youtube"]}

    monkeypatch.setattr(HttpFD, "real_download", after_another)
    saved.append(download(ID, tmp_path / "whole", lambda _: None)["file"])
    assert saved == [f"{ID}~2.webm"] * 3
    assert kept(tmp_path / "whole") == {f"{ID}~2.webm": WHOLE["Youtube"]}

    def after_the_other(mark: Path, **more: bool) -> None:
        monkeypatch.setattr(Path, "touch", touch)
        touch(mark)
        touch(mark, **more)

    monkeypatch.setattr(Path, "touch", after_the_other)
    taken = download(ID, tmp_path / "taken", lambda _: None)["file"]
    assert (taken, len(kept(tmp_path / "taken"))) == (f"{ID}~2.webm", 2)

    whole = threading.Barrier(2)

    def together(file: Path) -> None:
        whole.wait(5) if file.suffix == ".taken" else time.sleep(0.1)
        unlink(file)

    monkeypatch.setattr(Path, "unlink", together)
    with ThreadPoolExecutor(2) as pool:
        both = [pool.submit(download, ID, tmp_path / "both", print) for _ in range(2)]
    [name] = kept(tmp_path / "both")
    assert [each.result()["file"] for each in both] == [name] * 2
