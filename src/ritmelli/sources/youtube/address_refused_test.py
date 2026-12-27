import pytest

from ritmelli.sources.children import LIFE
from ritmelli.sources.youtube import address, attested
from ritmelli.sources.youtube import attested_test as edge
from ritmelli.sources.youtube.address_test import FORBIDDEN, UNAVAILABLE
from ritmelli.sources.youtube.address_test import slept as slept
from ritmelli.sources.youtube.address_told_test import FAST, GIVEN, Told, reasons
from ritmelli.sources.youtube.attested_refused_test import START, streams, youtube
from ritmelli.sources.youtube.attested_refused_test import now as now
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart
from ritmelli.sources.youtube.fakes_test import plant_music


@pytest.mark.parametrize("err", [FORBIDDEN, edge.NOT_A_BOT])
def test_a_song_that_the_usual_stream_fails_plays_at_once_through_the_fast_one(
    err: Exception, monkeypatch: pytest.MonkeyPatch, slept: list[float], recorded: Told
) -> None:
    asked = youtube(monkeypatch, "visitor-1", usual=lambda: err)
    attested.forget("visitor-0")
    assert streams(2) == {edge.FAST["url"]}
    assert (asked, slept) == (["usual", "visitor-1"] * 2, [])
    assert reasons(recorded)[-1] == (GIVEN, FAST | {"tries": 2, "fast_off": False})
    plant_music(monkeypatch)
    asked = youtube(monkeypatch, "visitor-2", other=FORBIDDEN, usual=lambda: err)
    assert streams(1) == {edge.FAST["url"]}
    assert asked == ["usual", "visitor-1", "usual", "visitor-2"]
    assert (slept, attested.refused_here) == ([address.PAUSE], (START, "visitor-0"))


def test_a_song_checks_refusal_only_at_start(monkeypatch: pytest.MonkeyPatch) -> None:
    def refused_meanwhile() -> object:
        attested.forget("visitor-0")
        attested.refused_here = attested.NEVER
        return FORBIDDEN

    plant_music(monkeypatch)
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

    attested.forget("visitor-0")
    for order in (["usual", "visitor-1"], ["visitor-1", "usual"]):
        plant_music(monkeypatch)
        asked = youtube(monkeypatch, "attested-1", usual=edge_ends_meanwhile)
        with pytest.raises(RuntimeError, match="403"):
            streams(1)
        assert streams(1) == {edge.FAST["url"]}
        assert asked == [*order, "usual", "usual", "attested-1"]
        now[0] += attested.REFUSAL
    assert slept == [address.PAUSE] * 4
    asked = youtube(monkeypatch, usual=lambda: UNAVAILABLE)
    attested.forget("visitor-0")
    with pytest.raises(RuntimeError, match="Video unavailable"):
        streams(1)
    assert (asked, slept) == (["usual", "visitor-2"], [address.PAUSE] * 4)


def test_refusal_in_memory(monkeypatch: pytest.MonkeyPatch, now: list[float]) -> None:
    asked = youtube(monkeypatch)
    attested.refused_here = START - LIFE, "expired"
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
        assert (streams(1), address.breaker) == ({edge.USUAL["url"]}, 1)
    edge.plant("attested-1", START)
    asked = youtube(monkeypatch, other=FORBIDDEN)
    assert streams(2) == {edge.USUAL["url"]}
    assert asked == ["attested-1", "usual", "usual"]
