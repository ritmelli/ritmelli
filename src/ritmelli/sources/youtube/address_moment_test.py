from typing import Any

import pytest

from ritmelli.sources.youtube import address
from ritmelli.sources.youtube.address_test import INFO, STREAM, VIDEO, WATCH
from ritmelli.sources.youtube.address_test import slept as slept
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart
from ritmelli.sources.youtube.fakes_test import plant_youtube_dl


def plant_moment(monkeypatch: pytest.MonkeyPatch, opens: int) -> None:
    now = [1000.0]

    def asked_for_3_s(_options: dict[str, Any]) -> object:
        now[0] += 3
        return INFO | {"available_at": opens}

    monkeypatch.setattr(address, "clock", lambda: now[0])
    plant_youtube_dl(monkeypatch, {WATCH: asked_for_3_s})


def test_the_usual_stream_sleeps_what_is_left_until_youtube_opens_its_audio(
    monkeypatch: pytest.MonkeyPatch, slept: list[float]
) -> None:
    monkeypatch.setattr(address, "breaker", int(address.TRIP))
    plant_moment(monkeypatch, 1007)
    assert address.resolve(VIDEO)["stream"] == STREAM
    assert slept == [4.0]


def test_a_stream_whose_moment_is_past_answers_at_once(
    monkeypatch: pytest.MonkeyPatch, slept: list[float]
) -> None:
    plant_moment(monkeypatch, 1002)
    assert address.resolve(VIDEO)["stream"] == STREAM
    assert slept == []
