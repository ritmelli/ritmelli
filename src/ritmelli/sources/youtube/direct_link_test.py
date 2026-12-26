import http.server
import os
import signal
import sqlite3
import sys
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any, ClassVar

import pytest
from yt_dlp import YoutubeDL
from yt_dlp.downloader.http import HttpFD
from yt_dlp.utils import DownloadError, PostProcessingError, UnavailableVideoError

from ritmelli.ports.process.child import Child, spawn
from ritmelli.sources.youtube import address, client
from ritmelli.sources.youtube.address_test import slept as slept
from ritmelli.sources.youtube.download import WAIT, download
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
SAME = f"{ID[:9]}_S"
HOLDS = """import pathlib, sys, ritmelli.sources.youtube.download as it
with it.turn(pathlib.Path(sys.argv[1])): print(flush=True), sys.stdin.read()"""


@pytest.fixture
def one_id(monkeypatch: pytest.MonkeyPatch, site: str) -> None:
    """Two sites that give one id, each with its own sound, but for SAME. Two ids that
    start with the same nine characters have one sound, twice as long in M4A, which its
    /live/ link gives as webm. Every file is whole at one time."""

    def answer(self: Any, url: str) -> dict[str, str]:
        video = self._match_id(url)
        owner = "Youtube" if video == SAME else self.ie_key()
        sound = f"{site}{owner}/{video[:9] * (600 if video == M4A else 300)}"
        ext = "m4a" if video == M4A and "/live/" not in url else "webm"
        return {"id": video, "title": self.ie_key(), "url": sound, "ext": ext}

    def at_one_time(part: str, whole: str, replace: Any = os.replace) -> None:
        os.utime(part, (1, 1))
        replace(part, whole)

    monkeypatch.setattr(os, "replace", at_one_time)
    monkeypatch.setattr(client, "kept_ydls", {})
    for extractor in ("bitchute.BitChuteIE", "youtube.YoutubeIE"):
        monkeypatch.setattr(f"yt_dlp.extractor.{extractor}._real_extract", answer)


def kept(folder: Path) -> Files:
    return {each.name: each.read_bytes() for each in folder.iterdir() if each.suffix}


@pytest.mark.timeout(30)
def test_a_video_of_youtube_has_no_byte_of_a_file_that_was_in_the_folder(
    one_id: None, site: str, tmp_path: Path
) -> None:
    left: list[tuple[str, Files]] = [
        (f"{ID}.webm", {}),
        (f"{ID}.webm", {f"{ID[:10]}{end}.webm": TUBE for end in ("q~2", "Q~20938475")}),
        (f"{ID}~2.webm", {f"{ID}.webm": OLD, f"{ID}~Vimeo.webm": TUBE}),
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
        (f"{ID}~2.webm", {f"{ID}~3.webm": TUBE, f"{ID}~2.webm": TUBE}),
        (f"{ID}~10.webm", {f"{ID}~{n}.webm": TUBE for n in range(2, 14)}),
        (f"{ID}~4.webm", {f"{ID}{each}.webm": OLD for each in ("", "~2", "~3")}),
    ]
    for number, (name, files) in enumerate(left):
        folder, video, seen = tmp_path / str(number) / "library", name[:11], set[int]()
        if files:
            folder.mkdir(parents=True)
        for old, data in files.items():
            (folder / old).write_bytes(data)
            os.utime(folder / old, (1, 1))
        pages = (f"https://www.youtube.com/live/{video}", f"{site}embeds/embed/{video}")
        for link in (video, pages[number % 8 // 7]):
            saved = download(link, folder, lambda _: None)
            assert saved["file"] == name
            assert saved["hit"] == client.hit(video, "Youtube", None, None)
            assert kept(folder) == files | {name: LONG if video == M4A else TUBE}
            seen.add((folder / name).stat().st_ino)
        assert len(seen) == 1


def test_a_song_of_another_site_with_the_id_of_a_video_has_its_own_record_and_file(
    one_id: None, tmp_path: Path
) -> None:
    page = "https://www.bitchute.com"
    asked = [
        (f"{page}/video/{ID}/", f"{ID}~BitChute"),
        (ID, ID),
        (f"{page}/embed/{ID}/", f"{ID}~BitChute"),
        (ID, ID),
        (f"{page}/video/{ID}/?from=youtu.be", f"{ID}~BitChute"),
        (f"{page}/video/{ID[:10]}/", ID[:10]),
        (f"{page}/video/{ID[:9]}/", ID[:9]),
        (f"{page}/video/{SAME}/", f"{SAME}~BitChute"),
        (SAME, SAME),
    ]
    for order in (asked, asked[::-1]):
        folder = tmp_path / order[0][1]
        for link, name in order:
            assert address.resolve(link)["id"] == name
            saved = download(link, folder, lambda _: None)
            title = "Youtube" if link in (ID, SAME) else "BitChute"
            hit = client.hit(name, title, None, None)
            assert saved == {"file": f"{name}.webm", "hit": hit}
            sound = WHOLE["Youtube" if SAME in link else title]
            assert (folder / f"{name}.webm").read_bytes() == sound
        assert set(kept(folder)) == {f"{name}.webm" for _, name in asked}


def closed(*_: object) -> None:
    raise BrokenPipeError("the app closed")


def test_a_cut_download_of_youtube_leaves_no_file_unless_it_has_its_own_folder(
    one_id: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def closed_in_parts(done: float) -> None:
        for part in [*tmp_path.rglob(f"{ID}~2.webm.part")]:
            part.with_suffix(".ytdl").touch()
            part.with_suffix(".part-Frag1").touch()
        closed(done)

    link, ended = f"https://www.bitchute.com/video/{ID}/", list[Any]()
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

    def another_after(file: Path) -> None:
        patched.undo()
        file.unlink()
        ended.append(download(ID, file.parent, print)["file"])

    with monkeypatch.context() as patched, pytest.raises(BrokenPipeError):
        patched.setattr(YoutubeDL, "post_process", closed)
        patched.setattr(Path, "unlink", another_after)
        download(ID, tmp_path / "another", print)
    assert kept(tmp_path / "another") == {ended[0]: TUBE}


@pytest.mark.timeout(30)
def test_what_another_process_holds_loses_no_error_and_no_download(
    one_id: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    unlink, connect, ends = Path.unlink, sqlite3.connect, [""]
    turns, other = iter(range(99)), list[Child]()

    def held_at_the_second(file: Path, timeout: float) -> sqlite3.Connection:
        assert timeout == WAIT
        if next(turns) == 1:
            other.append(spawn([sys.executable, "-c", HOLDS, str(tmp_path)]))
            assert other[0].stdout.readline()
        return connect(file, timeout=1)

    def held(file: Path, **_: bool) -> None:
        if file.name.endswith(ends[-1]):
            raise PermissionError("the file is open in another process")
        unlink(file)

    download(ID, tmp_path, lambda _: None)
    monkeypatch.setattr(sqlite3, "connect", held_at_the_second)
    assert download(ID, tmp_path, lambda _: None)["file"] == f"{ID}~2.webm"
    assert [*kept(tmp_path).values()].count(TUBE) == 2
    with pytest.raises(OSError, match="locked"):
        download(ID, tmp_path, lambda _: None)
    os.kill(other[0].pid, signal.SIGTERM)
    assert download(ID, tmp_path, lambda _: None)["file"] == f"{ID}.webm"
    monkeypatch.setattr(Path, "unlink", held)
    assert download(ID, tmp_path, lambda _: None)["file"] == f"{ID}~3.webm"
    with pytest.raises(UnavailableVideoError, match="the app closed"):
        download(ID, tmp_path, closed)
    for end in (".part", ".taken"):
        ends.append(end)
        with pytest.raises(UnavailableVideoError, match="the app closed"):
            download(ID, tmp_path / end, closed)
        assert [Path(each).suffix for each in kept(tmp_path / end)] == [end]
    monkeypatch.setattr(Path, "touch", held)
    with pytest.raises(PermissionError, match="the file is open"):
        download(ID, tmp_path / "closed to the app", lambda _: None)


def test_two_downloads_of_one_video_at_once_leave_one_whole_file_also_if_one_fails(
    one_id: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    real, last_step, touch = HttpFD.real_download, YoutubeDL.post_process, Path.touch
    both, saved = threading.Barrier(2), list[Any]()

    def after_another(self: Any, filename: str, info: Any, *moved: object) -> Any:
        monkeypatch.setattr(HttpFD, "real_download", real)
        monkeypatch.setattr(YoutubeDL, "post_process", last_step)
        if moved:
            os.utime(filename, (0, 0))
        saved.append(download(ID, Path(filename).parent, lambda _: None)["file"])
        if moved:
            raise PostProcessingError("the last step failed")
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

    monkeypatch.setattr(YoutubeDL, "post_process", after_another)
    with pytest.raises(DownloadError, match="the last step failed"):
        download(ID, tmp_path / "last step", lambda _: None)
    assert kept(tmp_path / "last step") == {saved[-1]: TUBE}

    def during_another(mark: Path, **more: bool) -> None:
        monkeypatch.setattr(Path, "touch", touch)
        live = f"https://www.youtube.com/live/{M4A}"
        saved.append(pool.submit(download, live, mark.parent, print))
        wait(saved[-1:], 0.5)
        touch(mark, **more)

    monkeypatch.setattr(Path, "touch", during_another)
    with ThreadPoolExecutor() as pool, pytest.raises(UnavailableVideoError):
        download(M4A, tmp_path / "mark", closed)
    assert kept(tmp_path / "mark") == {saved[-1].result()["file"]: LONG}

    def meets(done: float) -> None:
        if done == 1:
            both.wait(5)

    with ThreadPoolExecutor() as pool:
        two = [pool.submit(download, ID, tmp_path / "both", meets) for _ in range(2)]
    [name] = kept(tmp_path / "both")
    assert [each.result()["file"] for each in two] == [name] * 2
