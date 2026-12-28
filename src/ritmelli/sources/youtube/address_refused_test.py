from unittest.mock import DEFAULT, patch

import pytest

from ritmelli.sources.children import LIFE
from ritmelli.sources.youtube import address, attested, client
from ritmelli.sources.youtube import attested_test as edge
from ritmelli.sources.youtube.address_test import FORBIDDEN, UNAVAILABLE, VIDEO
from ritmelli.sources.youtube.address_test import slept as slept
from ritmelli.sources.youtube.address_told_test import FAST, GIVEN, Told, reasons
from ritmelli.sources.youtube.attested_refused_test import START, streams, youtube
from ritmelli.sources.youtube.attested_refused_test import now as now
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart


@pytest.mark.parametrize("err", [FORBIDDEN, edge.NOT_A_BOT])
def test_a_song_keeps_its_stream_order_but_skips_a_newly_refused_visitor(
    err: Exception, monkeypatch: pytest.MonkeyPatch, slept: list[float], recorded: Told
) -> None:
    def usual() -> Exception:
        if asked.count("usual") == 1:
            edge.plant(new, at)
            attested.disk.write(shared, {"visitor": new, "at": at})
        return err

    shared = attested.refusal_place
    for at, new, order in (
        (START - 1, "attested-1", ["visitor-1", "usual", "visitor-2"]),
        (START, "attested-2", ["usual", "visitor-1", "usual", "visitor-2"]),
    ):
        asked = youtube(monkeypatch, "visitor-2", other=FORBIDDEN, usual=usual)
        with patch.object(attested, "refusal_place", wraps=shared) as held:
            held.read_text.side_effect = [DEFAULT, DEFAULT, PermissionError]
            assert streams(1) == {edge.FAST["url"]}
        assert (attested.refused_here, streams(2)) == ((at, new), {edge.FAST["url"]})
        assert asked == order + ["usual", "visitor-2"] * 2
        assert reasons(recorded)[-1] == (GIVEN, FAST | {"tries": 2, "fast_off": False})
    assert slept == [address.PAUSE] * 2


def test_a_song_refused_on_the_fast_stream_asks_it_once_also_when_a_new_visitor_comes(
    monkeypatch: pytest.MonkeyPatch, slept: list[float], now: list[float]
) -> None:
    def edge_ends_meanwhile() -> object:
        if asked.count("usual") == 2:
            edge.plant("attested-1", now[0])
        return FORBIDDEN

    attested.forget("visitor-0", trusted=False)
    for order in (["usual", "visitor-1"], ["visitor-1", "usual"]):
        asked = youtube(monkeypatch, "attested-1", usual=edge_ends_meanwhile)
        with pytest.raises(RuntimeError, match="403"):
            streams(1)
        assert streams(1) == {edge.FAST["url"]}
        assert asked == [*order, "usual", "usual", "attested-1"]
        now[0] += attested.REFUSAL
    asked = youtube(monkeypatch, usual=lambda: UNAVAILABLE)
    attested.forget("visitor-0", trusted=False)
    with pytest.raises(RuntimeError, match="Video unavailable"):
        streams(1)
    assert (asked, slept) == (["usual", "visitor-1"], [address.PAUSE] * 4)


def test_a_failed_read_preserves_the_refusal_and_the_next_visitor(
    monkeypatch: pytest.MonkeyPatch, now: list[float], attested_apart: edge.Begun
) -> None:
    edge.plant("attested-1", now[0])
    attested.forget("attested-1", trusted=True)
    attested.refused_here = attested.NEVER
    now[0] += 1
    with patch.object(attested, "place", read_text=edge.disk_failed):
        attested.forget("visitor-1", trusted=False)
    assert attested.visitor() is None
    asked = youtube(monkeypatch, "visitor-1", usual=lambda: answer)
    refusal = attested.refusal_place
    for program in (None, edge.PROGRAM):
        monkeypatch.setattr(attested, "edge", lambda program=program: program)
        for answer, result in ((FORBIDDEN, edge.FAST), (edge.USUAL, edge.USUAL)):
            attested.refused_here = attested.NEVER
            with patch.object(attested, "place", read_text=edge.disk_failed):
                attested.forget("attested-0", trusted=True)
            with patch.object(attested, "refusal_place", wraps=refusal) as held:
                held.read_text.side_effect = [DEFAULT, PermissionError, DEFAULT]
                assert streams(1) == {result["url"]}
                assert held.read_text.call_count == (2 if answer is FORBIDDEN else 1)
    assert asked == ["usual", "visitor-1", "usual"] * 2
    usual = iter([edge.USUAL, FORBIDDEN])
    asked = youtube(monkeypatch, "visitor-1", usual=usual.__next__)
    with patch.object(attested, "locked_file", edge.refused):
        attested.forget("visitor-1", trusted=False)
        assert attested.visitor() is None
        edge.plant("attested-2", now[0])
        music = client.music()
        attested.forget("attested-2", trusted=True)
        assert attested.visitor() is None and client.music() is music
    attested.refused_here = attested.NEVER
    assert attested.visitor() == "attested-2"
    now[0] += 900
    with patch.object(attested, "place", wraps=attested.place) as src:
        src.read_text.side_effect = [PermissionError, DEFAULT, DEFAULT, PermissionError]
        assert streams(1) == {edge.USUAL["url"]} and not attested_apart
    assert attested.disk.read(refusal) == {"visitor": "attested-1", "at": START}
    assert streams(1) == {edge.FAST["url"]}
    assert asked == ["attested-2", "usual", "usual", "visitor-1"]


def test_refusals_in_memory(monkeypatch: pytest.MonkeyPatch, now: list[float]) -> None:
    usual = iter([edge.USUAL, FORBIDDEN])
    asked = youtube(monkeypatch, "visitor-2", usual=lambda: next(usual, edge.USUAL))
    attested.refused_here = START - LIFE, "expired"
    attested.place.write_text("{", encoding="utf-8")
    assert streams(1) == {edge.USUAL["url"]}
    assert address.resolve(VIDEO)["stream"] == edge.FAST["url"]
    assert asked == ["visitor-1", "usual", "usual", "visitor-2"]
    edge.plant("attested-1", now[0])
    now[0] += 1
    monkeypatch.setattr(attested.disk, "TRIES", 1)
    monkeypatch.setattr(attested.os, "replace", edge.refused)
    assert streams(2) == {edge.USUAL["url"]}
    for broken in ("{", '{"visitor": "v", "at": "x"}', '{"visitor": 1, "at": 50001.0}'):
        attested.refusal_place.write_text(broken, encoding="utf-8")
        assert streams(1) == {edge.USUAL["url"]}
    assert asked[4:] == ["attested-1", *["usual"] * 5]


def test_refusal_keeps_the_failure_count(monkeypatch: pytest.MonkeyPatch) -> None:
    for error in (FORBIDDEN, edge.NOT_A_BOT):
        youtube(monkeypatch, other=error)
        assert (streams(1), address.breaker) == ({edge.USUAL["url"]}, 1)
    edge.plant("attested-1", START)
    asked = youtube(monkeypatch, other=FORBIDDEN)
    assert streams(2) == {edge.USUAL["url"]}
    assert asked == ["attested-1", "usual", "usual"]
