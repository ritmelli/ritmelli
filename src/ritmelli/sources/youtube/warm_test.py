import pytest

from ritmelli.sources.youtube import address, attested, client, warm
from ritmelli.sources.youtube.fakes_test import FakeMusic, plant_music, plant_youtube_dl
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart

HEAD = ["HEAD https://www.youtube.com/robots.txt", "read", "closed"]


def test_the_warm_renews_the_youtube_dl_that_the_fast_stream_then_takes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(address, "breaker", address.breaker)
    plant_music(monkeypatch, FakeMusic("visitor-1", {}))
    watch = "https://www.youtube.com/watch?v=abcdefghijk"
    given = {"url": "https://media.example/a", "id": "abcdefghijk"}
    made = plant_youtube_dl(monkeypatch, {watch: given})
    warm.warm()
    assert address.resolve("abcdefghijk")["stream"] == "https://media.example/a"
    assert [(fake.opened, fake.asked) for fake in made] == [(HEAD, [watch])]


def test_with_the_breaker_open_or_no_visitor_id_the_warm_takes_the_usual_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(address, "breaker", 2)
    music = FakeMusic("visitor-1", {})
    plant_music(monkeypatch, music)
    made = plant_youtube_dl(monkeypatch, {})
    warm.warm()
    assert client.kept_music is music
    monkeypatch.setattr(address, "breaker", 0)
    monkeypatch.setattr(attested, "refusal_stands", lambda: True)
    warm.warm()
    monkeypatch.setattr(attested, "refusal_stands", lambda: False)
    plant_music(monkeypatch, FakeMusic("", {}), FakeMusic("", {}))
    warm.warm()
    usual = [("extractor_args" in fake.options, fake.opened) for fake in made]
    assert usual == [(False, HEAD * 3)]
