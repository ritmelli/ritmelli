from pathlib import Path
from typing import Any

import pytest

from ritmelli.sources.youtube import address, attested, client
from ritmelli.sources.youtube.attested_test import plant
from ritmelli.sources.youtube.download import download
from ritmelli.sources.youtube.download_test import VIDEO as OTHER
from ritmelli.sources.youtube.download_test import no_real_priority as no_real_priority
from ritmelli.sources.youtube.fakes_test import FakeMusic, plant_music, plant_youtube_dl
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart

ID = "fJ9rUzIMcZQ"
VIDEO = OTHER | {"id": ID}
WATCH = f"https://www.youtube.com/watch?v={ID}"
NOT_A_BOT = f"ERROR: [youtube] {ID}: Sign in to confirm you're not a bot."
REFUSAL = RuntimeError(NOT_A_BOT)
AGED = RuntimeError(f"ERROR: [youtube] {ID}: Sign in to confirm your age.")
FORBIDDEN = RuntimeError("ERROR: HTTP Error 403: Forbidden")


def test_a_refused_download_asks_again_with_the_request_of_the_fast_stream(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def by_request(options: dict[str, Any]) -> object:
        if "extractor_args" not in options:
            return REFUSAL
        Path(options["outtmpl"] % VIDEO).write_bytes(b"audio")
        return VIDEO

    plant_music(monkeypatch, FakeMusic("visitor-1", {}))
    made = plant_youtube_dl(monkeypatch, {WATCH: by_request})
    done: list[float] = []
    assert download(ID, tmp_path, done.append) == {
        "file": f"{ID}.webm",
        "hit": client.hit(ID, "Paper Moons", 186.0, "Lumen Vale"),
    }
    usual, again = (fake.options for fake in made)
    fast = address.FAST_STREAM | {"visitor_data": ["visitor-1"]}
    assert again == usual | {"extractor_args": {"youtube": fast}}


@pytest.mark.parametrize(
    ("failure", "temporary", "visitor"),
    [(AGED, False, "visitor-1"), (REFUSAL, True, "visitor-1"), (REFUSAL, False, "")],
)
def test_another_failure_a_temporary_download_or_no_visitor_ends_on_one_request(
    failure: Exception,
    temporary: bool,
    visitor: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    plant_music(monkeypatch, FakeMusic(visitor, {}))
    made = plant_youtube_dl(monkeypatch, {WATCH: failure})
    done: list[float] = []
    with pytest.raises(RuntimeError) as failed:
        download(ID, tmp_path, done.append, temporary=temporary)
    assert failed.value is failure
    assert [fake.downloaded for fake in made] == [[WATCH]]


@pytest.mark.parametrize(
    ("second", "left"), [(RuntimeError(NOT_A_BOT), None), (FORBIDDEN, "attested-1")]
)
def test_a_second_failure_ends_the_download_and_not_a_bot_drops_its_visitor(
    second: Exception,
    left: str | None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    def by_request(options: dict[str, Any]) -> object:
        return second if "extractor_args" in options else REFUSAL

    plant("attested-1", attested.clock())
    made = plant_youtube_dl(monkeypatch, {WATCH: by_request})
    done: list[float] = []
    with pytest.raises(RuntimeError) as failed:
        download(ID, tmp_path, done.append)
    assert failed.value is second
    assert [fake.downloaded for fake in made] == [[WATCH], [WATCH]]
    assert attested.visitor() == left
