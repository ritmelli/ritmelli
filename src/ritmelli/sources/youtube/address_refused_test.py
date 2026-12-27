import pytest

from ritmelli.sources.youtube import address, attested
from ritmelli.sources.youtube import attested_test as edge
from ritmelli.sources.youtube.address_test import FORBIDDEN, UNAVAILABLE
from ritmelli.sources.youtube.address_test import slept as slept
from ritmelli.sources.youtube.attested_refused_test import START, streams, youtube
from ritmelli.sources.youtube.attested_refused_test import now as now
from ritmelli.sources.youtube.fakes_test import FakeMusic, plant_music
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart


@pytest.mark.parametrize("error", [FORBIDDEN, edge.NOT_A_BOT])
def test_a_song_that_the_usual_stream_fails_plays_at_once_through_the_fast_one(
    error: Exception, monkeypatch: pytest.MonkeyPatch, slept: list[float]
) -> None:
    asked = youtube(monkeypatch, "visitor-1", usual=lambda: error)
    attested.forget("visitor-0")
    assert streams(2) == {edge.FAST["url"]}
    assert asked == ["usual", "visitor-1"] * 2
    assert slept == []
    plant_music(monkeypatch, *(FakeMusic(f"visitor-{n}", {}) for n in (1, 2)))
    asked = youtube(monkeypatch, "visitor-2", other=FORBIDDEN, usual=lambda: error)
    assert streams(1) == {edge.FAST["url"]}
    assert asked == ["usual", "visitor-1", "usual", "visitor-2"]
    assert slept == [address.PAUSE]
    assert attested.refused_here == (START, "visitor-0")


def test_a_song_checks_refusal_only_at_start(monkeypatch: pytest.MonkeyPatch) -> None:
    def refused_meanwhile() -> object:
        attested.forget("visitor-0")
        attested.refused_here = attested.NEVER
        return FORBIDDEN

    plant_music(monkeypatch, *(FakeMusic(f"visitor-{n}", {}) for n in (1, 2)))
    asked = youtube(monkeypatch, "visitor-2", other=FORBIDDEN, usual=refused_meanwhile)
    assert streams(2) == {edge.FAST["url"]}
    assert asked == ["visitor-1", "usual", "visitor-2", "usual", "visitor-2"]


def test_a_song_refused_on_the_fast_stream_asks_it_once_also_when_a_new_visitor_comes(
    monkeypatch: pytest.MonkeyPatch, slept: list[float], now: list[float]
) -> None:
    def edge_ends_meanwhile() -> object:
        if asked.count("usual") == 2:
            edge.plant("attested-1", now[0])
        return FORBIDDEN

    asked = youtube(monkeypatch, "attested-1", usual=edge_ends_meanwhile)
    attested.forget("visitor-0")
    for order in (["usual", "visitor-1"], ["visitor-1", "usual"]):
        plant_music(monkeypatch, *(FakeMusic(f"visitor-{n}", {}) for n in (1, 2, 3)))
        asked.clear()
        with pytest.raises(RuntimeError, match="403"):
            streams(1)
        assert asked == [*order, "usual", "usual"]
        assert streams(1) == {edge.FAST["url"]}
        assert asked[4:] == ["attested-1"]
        now[0] += attested.REFUSAL
    assert slept == [address.PAUSE] * 4
    asked = youtube(monkeypatch, usual=lambda: UNAVAILABLE)
    attested.forget("visitor-0")
    with pytest.raises(RuntimeError, match="Video unavailable"):
        streams(1)
    assert asked == ["usual", "visitor-2"]
    assert slept == [address.PAUSE] * 4


def test_a_child_refused_with_the_file_held_or_broken_does_not_ask_twice(
    monkeypatch: pytest.MonkeyPatch, now: list[float]
) -> None:
    asked = youtube(monkeypatch)
    attested.refused_here = START - attested.REFUSAL, "expired"
    attested.place.write_text("{", encoding="utf-8")
    assert streams(2) == {edge.USUAL["url"]}
    edge.plant("attested-1", now[0])
    now[0] += 1
    monkeypatch.setattr(attested.disk, "TRIES", 1)
    monkeypatch.setattr(attested.os, "replace", edge.refused)
    assert streams(2) == {edge.USUAL["url"]}
    for broken in ("{", '{"visitor": "v", "at": "x"}', '{"visitor": 1, "at": 50001.0}'):
        attested.refusal_place.write_text(broken, encoding="utf-8")
        assert streams(1) == {edge.USUAL["url"]}
    assert asked == ["visitor-1", *["usual"] * 2, "attested-1", *["usual"] * 5]


def test_refusal_keeps_the_failure_count(monkeypatch: pytest.MonkeyPatch) -> None:
    for error in (FORBIDDEN, edge.NOT_A_BOT):
        youtube(monkeypatch, other=error)
        assert streams(1) == {edge.USUAL["url"]}
        assert address.breaker == 1
    edge.plant("attested-1", START)
    asked = youtube(monkeypatch, other=FORBIDDEN)
    assert streams(2) == {edge.USUAL["url"]}
    assert asked == ["attested-1", "usual", "usual"]
