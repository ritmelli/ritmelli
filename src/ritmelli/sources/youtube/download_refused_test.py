from pathlib import Path
from typing import Any

import pytest

from ritmelli.sources.youtube import address, attested, client
from ritmelli.sources.youtube.address_test import FORBIDDEN
from ritmelli.sources.youtube.attested_test import NOT_A_BOT, WATCH, new_child, plant
from ritmelli.sources.youtube.attested_test import VIDEO as ID
from ritmelli.sources.youtube.download import EndlessPP, download
from ritmelli.sources.youtube.download_test import VIDEO as OTHER
from ritmelli.sources.youtube.download_test import no_real_priority as no_real_priority
from ritmelli.sources.youtube.fakes_test import FakeMusic, plant_music, plant_youtube_dl
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart

VIDEO = OTHER | {"id": ID, "uploader": None}
AGED = RuntimeError(f"ERROR: [youtube] {ID}: Sign in to confirm your age.")


def test_a_refused_download_asks_the_fast_stream_and_the_channel_of_a_song_it_keeps(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def by_request(options: dict[str, Any]) -> object:
        if "extractor_args" not in options:
            return NOT_A_BOT
        Path(options["outtmpl"] % VIDEO).write_bytes(b"audio")
        return VIDEO

    song = {"videoDetails": {"author": "Lumen Vale"}}
    plant_music(monkeypatch, FakeMusic("visitor-1", {"song": {ID: song}}))
    made = plant_youtube_dl(monkeypatch, {WATCH: by_request})
    assert download(ID, tmp_path, lambda _: None) == {
        "file": f"{ID}.webm",
        "hit": client.hit(ID, "Paper Moons", 186.0, "Lumen Vale"),
    }
    usual, again = (fake.options for fake in made)
    fast = address.FAST_STREAM | {"visitor_data": ["visitor-1"]}
    assert again == usual | {"extractor_args": {"youtube": fast}}
    monkeypatch.setattr(EndlessPP, "skipped", True)
    monkeypatch.setattr(client, "channel_of", pytest.fail)
    assert download(ID, tmp_path, lambda _: None) == {"endless": True}


@pytest.mark.parametrize(
    ("failure", "temporary", "visitor"),
    [
        (AGED, False, "visitor-1"),
        (NOT_A_BOT, True, "visitor-1"),
        (NOT_A_BOT, False, ""),
    ],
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
    with pytest.raises(RuntimeError) as failed:
        download(ID, tmp_path, lambda _: None, temporary=temporary)
    assert failed.value is failure
    assert [fake.downloaded for fake in made] == [[WATCH]]


@pytest.mark.parametrize(
    ("second", "left"),
    [(RuntimeError(str(NOT_A_BOT)), None), (FORBIDDEN, "attested-1")],
)
def test_a_second_failure_ends_the_download_and_not_a_bot_drops_its_visitor(
    second: Exception,
    left: str | None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    def by_request(options: dict[str, Any]) -> object:
        return second if "extractor_args" in options else NOT_A_BOT

    answers = {"usual": NOT_A_BOT, "old": second, "new": {"url": WATCH, "id": ID}}
    for place in (tmp_path / "gone" / "visitor.json", attested.place):
        monkeypatch.setattr(attested, "place", place)
        new_child(monkeypatch, answers.get, "old", "new")
        with pytest.raises(RuntimeError):
            download(ID, tmp_path, lambda _: None)
        assert address.breaker == (0 if left or place.parent.exists() else address.TRIP)
    assert attested.refused() == (left is None)
    assert address.resolve(ID)["stream"] == WATCH
    plant("attested-1", attested.clock())
    made = plant_youtube_dl(monkeypatch, {WATCH: by_request})
    with pytest.raises(RuntimeError) as failed:
        download(ID, tmp_path, lambda _: None)
    assert failed.value is second
    assert [fake.downloaded for fake in made] == [[WATCH], [WATCH]]
    assert address.fast_visitor() == (left or "new", left is not None)
