import http.server
from collections.abc import Iterator
from pathlib import Path
from typing import Any, ClassVar

import pytest
from yt_dlp import YoutubeDL
from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import DownloadError

from ritmelli.features.library.state import Record
from ritmelli.kernel import Event, State
from ritmelli.sources.youtube import client
from ritmelli.sources.youtube.download import download
from ritmelli.sources.youtube.download_test import no_real_priority as no_real_priority
from ritmelli.storage.effects import AudioFile, AudioReleased, DeleteAudio, SaveShelf
from ritmelli.storage.shelf import run
from ritmelli.update.download_test import local_url

ID = "UGlrF9o9b-Q"
MIRROR = f"https://yewtu.be/watch?v={ID}"
ELSEWHERE = f"https://www.bitchute.com/video/{ID}/"
OWN = f"{ID}.youtube.webm"
SOUND = b"Youtube" * 1000


class Sounds(http.server.BaseHTTPRequestHandler):
    asked: ClassVar[list[str]] = []
    drops = False

    def do_GET(self) -> None:
        self.asked.append(self.path)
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
    monkeypatch.setattr(Sounds, "asked", [])
    (tmp_path / "library").mkdir()
    return tmp_path / "library"


def saved(target: str, library: Path, temporary: bool = False) -> dict[str, object]:
    return download(target, library, lambda _: None, temporary=temporary)


def files(library: Path) -> dict[str, bytes]:
    left = [each for each in library.iterdir() if each.suffix != ".json"]
    return {each.name: each.read_bytes() for each in left}


def test_a_video_gets_its_own_sound_beside_what_another_site_left_under_its_id(
    library: Path,
) -> None:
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
    assert Sounds.asked == ["/Youtube", "/Youtube"]


def test_a_download_that_drops_leaves_no_file_and_the_next_one_gets_it_whole(
    library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Sounds, "drops", True)
    with pytest.raises(DownloadError):
        saved(ID, library)
    assert files(library) == {}
    monkeypatch.setattr(Sounds, "drops", False)
    saved(ID, library)
    assert files(library) == {OWN: SOUND}


def test_a_song_deleted_in_use_and_saved_again_has_one_file_and_no_new_download(
    library: Path,
) -> None:
    emit = list[Event]().append
    run.opened(library.parent, State())

    def save(target: str) -> None:
        file = AudioFile(ID, str(saved(target, library)["file"]))
        record = Record(ID, "Youtube", None, ID, None, None, "2000")
        run.save_shelf(SaveShelf((record,), (file,)), emit)

    save(ID)
    run.save_shelf(SaveShelf(()), emit)
    save(MIRROR)
    while_measured = files(library)
    for _ in range(2):
        save(ID)
        run.save_shelf(SaveShelf(()), emit)
        run.delete_audio(DeleteAudio(ID, in_use=True), emit)
    while_playing = files(library)
    run.audio_released(AudioReleased(str(library / OWN)), emit)

    assert while_measured == while_playing == {OWN: SOUND}
    assert (files(library), Sounds.asked) == ({}, ["/Youtube"])
