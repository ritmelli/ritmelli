import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from ritmelli.sources.youtube import address, attested, client
from ritmelli.sources.youtube.address_moment_test import PLAYLIST, requested
from ritmelli.sources.youtube.address_test import FORBIDDEN
from ritmelli.sources.youtube.attested_test import NOT_A_BOT, WATCH, plant
from ritmelli.sources.youtube.attested_test import VIDEO as ID
from ritmelli.sources.youtube.download import download
from ritmelli.sources.youtube.download_refused_test import VIDEO
from ritmelli.sources.youtube.download_test import no_real_priority as no_real_priority
from ritmelli.sources.youtube.failures_test import CARRIED, RELEASE, SECRETS, Told
from ritmelli.sources.youtube.fakes_test import FakeMusic, plant_music, plant_youtube_dl
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart

type Line = tuple[str, str, dict[str, float]]
type Answer = Callable[[dict[str, Any]], object]

PRIVATE = RuntimeError(
    f"ERROR: [youtube] {ID}: Private video. "
    "Sign in if you've been granted access to this video"
)
LIMITED = RuntimeError("HTTP Error 429: Too Many Requests")
REFUSED_AGAIN = RuntimeError(f"{NOT_A_BOT} {CARRIED}")
TRUSTED = "tok_segredo"


def saves(options: dict[str, Any]) -> object:
    Path(options["outtmpl"] % VIDEO).write_bytes(b"audio")
    return VIDEO


def refused_once(then: Answer) -> Answer:
    def answer(options: dict[str, Any]) -> object:
        return then(options) if "extractor_args" in options else NOT_A_BOT

    return answer


def line(kind: str, **numbers: bool) -> Line:
    return "reason", f"youtube.download_{kind}", {"yt_dlp": RELEASE, **numbers}


def lines(recorded: Told) -> list[Line]:
    return [(told["kind"], told["code"], told["numbers"]) for told in recorded]


def test_a_failure_of_the_only_request_tells_its_kind_in_one_line(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, recorded: Told
) -> None:
    asked: list[tuple[object, bool, str]] = [
        (PRIVATE, False, "visitor-1"),
        (LIMITED, False, "visitor-1"),
        (VIDEO, False, "visitor-1"),
        (NOT_A_BOT, True, "visitor-1"),
        (NOT_A_BOT, False, ""),
    ]
    for answer, temporary, visitor in asked:
        plant_music(monkeypatch, FakeMusic(visitor, {}))
        plant_youtube_dl(monkeypatch, {WATCH: answer})
        with pytest.raises(RuntimeError):
            download(ID, tmp_path, lambda _: None, temporary=temporary)
    first = {"fast": False, "attested": False, "recovered": False}
    kinds = ("video", "limit", "other", "bot", "bot")
    assert lines(recorded) == [line(kind, **first) for kind in kinds]
    plant_music(monkeypatch, FakeMusic("", {}))
    with pytest.raises(RuntimeError, match="no YouTube Music visitor id"):
        address.fast_visitor()


def test_a_second_request_that_saves_recovers_the_first_and_a_good_first_tells_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, recorded: Told
) -> None:
    plant_music(monkeypatch, FakeMusic("visitor-1", {"song": {ID: {}}}))
    for answer in (refused_once(saves), saves):
        plant_youtube_dl(monkeypatch, {WATCH: answer})
        download(ID, tmp_path, lambda _: None)
    recovered = line("bot", fast=False, attested=False, recovered=True)
    assert lines(recorded) == [recovered]
    assert [left.name for left in tmp_path.iterdir()] == [f"{ID}.webm"]


@pytest.mark.parametrize(
    ("trusted", "second", "kind"),
    [
        (TRUSTED, REFUSED_AGAIN, "bot"),
        (None, FORBIDDEN, "other"),
        (TRUSTED, VIDEO, "other"),
    ],
)
def test_a_second_request_that_fails_tells_whose_visitor_it_sent_though_dropped_since(
    trusted: str | None,
    second: object,
    kind: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    recorded: Told,
) -> None:
    read = attested.visitor

    def dropped_once_chosen() -> str | None:
        chosen = read()
        attested.forget(chosen)
        return chosen

    plant(trusted, attested.clock())
    monkeypatch.setattr(attested, "visitor", dropped_once_chosen)
    plant_music(monkeypatch, FakeMusic("visitor-1", {}))
    made = plant_youtube_dl(monkeypatch, {WATCH: refused_once(lambda _: second)})
    with pytest.raises(RuntimeError):
        download(ID, tmp_path, lambda _: None)
    sent = made[1].options["extractor_args"]["youtube"]["visitor_data"]
    assert sent == [trusted or "visitor-1"]
    again = line(kind, fast=True, attested=trusted is not None, recovered=False)
    first = line("bot", fast=False, attested=False, recovered=False)
    assert lines(recorded) == [again, first]
    written = json.dumps(recorded)
    assert not [secret for secret in (TRUSTED, ID, *SECRETS) if secret in written]


def test_the_download_of_a_playlist_leaves_the_file_of_its_first_video_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def downloads(options: dict[str, Any]) -> dict[str, Any]:
        videos = requested(options)
        for video in videos:
            Path(options["outtmpl"] % video).write_bytes(b"audio")
        return {"entries": videos}

    plant_youtube_dl(monkeypatch, {PLAYLIST: downloads})
    assert download(PLAYLIST, tmp_path, lambda _: None) == {
        "file": "abcdefghijk.webm",
        "hit": client.hit("abcdefghijk", "Paper Moons", 186.0, "Lumen Vale"),
    }
    assert [left.name for left in tmp_path.iterdir()] == ["abcdefghijk.webm"]
