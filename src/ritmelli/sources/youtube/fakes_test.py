from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from ritmelli.sources.youtube import attested, client


class FakeResponse:
    def __init__(self, opened: list[str]) -> None:
        self.opened = opened

    def read(self) -> bytes:
        self.opened.append("read")
        return b""

    def close(self) -> None:
        self.opened.append("closed")


class FakeYoutubeDL:
    def __init__(self, infos: dict[str, Any], options: dict[str, Any]) -> None:
        self.infos = infos
        self.options = options
        self.downloads: list[bool] = []
        self.asked: list[str] = []
        self.downloaded: list[str] = []
        self.opened: list[str] = []
        options["compat_opts"] = set[str]()

    def add_post_processor(self, pp: object, when: str) -> None:
        pass

    def extract_info(self, url: str, download: bool) -> Any:
        self.downloads.append(download)
        self.asked.append(url)
        if download:
            self.downloaded.append(url)
        info = self.infos[url]
        if callable(info):
            info = info(self.options)
        if isinstance(info, Exception):
            raise info
        return info

    def urlopen(self, request: Any) -> FakeResponse:
        self.opened.append(f"{request.method} {request.url}")
        return FakeResponse(self.opened)

    def prepare_filename(self, info: dict[str, Any]) -> str:
        return self.options["outtmpl"] % info


class FakeMusic:
    def __init__(self, visitor: str, answers: dict[str, dict[str, Any]]) -> None:
        self.headers = {"X-Goog-Visitor-Id": visitor}
        self.answers = answers
        self.radios: list[dict[str, object]] = []

    def search(self, query: str, **_: object) -> Any:
        return self.answers["search"][query]

    def get_watch_playlist(self, videoId: str, **asked: object) -> Any:
        self.radios.append({"videoId": videoId, **asked})
        radio = self.answers["radio"][videoId]
        if isinstance(radio, Exception):
            raise radio
        return radio

    def get_artist(self, channelId: str) -> Any:
        return self.answers["artist"][channelId]

    def get_song(self, videoId: str) -> Any:
        song = self.answers["song"][videoId]
        if isinstance(song, Exception):
            raise song
        return song

    def suggestions(self, text: str) -> Any:
        answer = self.answers["suggestions"][text]
        if isinstance(answer, Exception):
            raise answer
        return answer


def plant_youtube_dl(
    monkeypatch: pytest.MonkeyPatch, infos: dict[str, Any]
) -> list[FakeYoutubeDL]:
    made: list[FakeYoutubeDL] = []

    def build(options: dict[str, Any]) -> FakeYoutubeDL:
        made.append(FakeYoutubeDL(infos, options))
        return made[-1]

    monkeypatch.setattr(client, "YoutubeDL", build)
    monkeypatch.setattr(client, "kept_ydls", {})
    return made


@pytest.fixture(autouse=True)
def attested_apart(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> list[Callable[[], None]]:
    def no_edge(argv: Sequence[str], timeout: float) -> tuple[int, str]:
        raise TimeoutError(f"{argv[0]} ran in a test, past {timeout} s")

    started: list[Callable[[], None]] = []
    monkeypatch.setattr(attested, "place", tmp_path / "visitor.json")
    monkeypatch.setattr(attested, "start", started.append)
    monkeypatch.setattr(attested, "run", no_edge)
    monkeypatch.setattr(attested, "told", set[str]())
    monkeypatch.setattr(attested, "refusal_place", tmp_path / "refusal.json")
    monkeypatch.setattr(attested, "refused_here", attested.refused_here)
    monkeypatch.setattr(attested, "unverified", attested.NEVER)
    return started


def plant_music(monkeypatch: pytest.MonkeyPatch, *fakes: FakeMusic) -> None:
    fakes = fakes or (FakeMusic("visitor-1", {}), FakeMusic("visitor-2", {}))
    monkeypatch.setattr(client, "Music", iter(fakes).__next__)
    monkeypatch.setattr(client, "kept_music", None)
