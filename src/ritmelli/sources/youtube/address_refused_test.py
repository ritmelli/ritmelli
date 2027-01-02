import os
from pathlib import Path
from typing import Any

import pytest

from ritmelli.sources.youtube import address, attested
from ritmelli.sources.youtube.address_test import FORBIDDEN, UNAVAILABLE
from ritmelli.sources.youtube.address_test import slept as slept
from ritmelli.sources.youtube.attested_test import (
    FAST,
    NOT_A_BOT,
    PAGE,
    PLAYED,
    PROGRAM,
    USUAL,
    VIDEO,
    Begun,
    disk_failed,
    edge_run,
    new_child,
    plant,
)
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart

START = 2_000_000_000.0


def test_a_song_asks_a_refused_fast_stream_once_after_the_usual_one_fails(
    monkeypatch: pytest.MonkeyPatch, slept: list[float]
) -> None:
    songs = [
        [("visitor-1", NOT_A_BOT), ("usual", USUAL)],
        [("usual", FORBIDDEN), ("visitor-2", FAST)],
        [("usual", UNAVAILABLE), ("visitor-3", FAST)],
        [("usual", UNAVAILABLE), ("visitor-4", UNAVAILABLE)],
        [("usual", UNAVAILABLE), ("visitor-5", UNAVAILABLE)],
        [("usual", UNAVAILABLE), ("visitor-6", NOT_A_BOT)],
        [("usual", UNAVAILABLE), ("visitor-7", FORBIDDEN)],
        [("usual", FORBIDDEN), ("visitor-8", FORBIDDEN), ("usual", UNAVAILABLE)],
        [("usual", UNAVAILABLE)],
    ]
    requests = [request for song in songs for request in song]
    answers = iter([answer for _, answer in requests])
    visitors = [f"visitor-{n}" for n in range(1, 9)]
    asked = new_child(monkeypatch, lambda _: next(answers), *visitors)
    monkeypatch.setattr(address, "breaker", 1)
    given = [address.resolve(VIDEO)["stream"] for _ in range(3)]
    assert given == [USUAL["url"], FAST["url"], FAST["url"]]
    for _ in songs[3:]:
        with pytest.raises(RuntimeError, match="Video unavailable"):
            address.resolve(VIDEO)
    assert asked == [way for way, _ in requests]
    assert slept == [address.PAUSE] * 7
    assert len(list(attested.place.with_name(attested.REFUSED).iterdir())) == 1


def test_a_visitor_attested_during_a_song_that_was_refused_waits_for_the_next_song(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def answer(asked: str) -> object:
        if asked.startswith("visitor"):
            plant(asked.replace("visitor", "attested"), attested.clock())
        return FAST if "attested" in asked else FORBIDDEN if "3" in asked else NOT_A_BOT

    firsts = ["visitor-1", "usual"], ["usual", "visitor-2"], ["usual", "visitor-3"]
    for n, first in enumerate(firsts, 1):
        asked = new_child(monkeypatch, answer, f"visitor-{n}")
        with pytest.raises(RuntimeError, match="not a bot"):
            address.resolve(VIDEO)
        assert address.resolve(VIDEO)["stream"] == FAST["url"]
        assert asked == [*first, "usual", "usual", f"attested-{n}"]
        attested.refuse(f"attested-{n}", True)


def test_while_youtube_refuses_each_visitor_edge_waits_between_two_runs(
    monkeypatch: pytest.MonkeyPatch, attested_apart: Begun
) -> None:
    now, runs = [START], list[float]()
    monkeypatch.setattr(attested, "clock", lambda: now[0])
    monkeypatch.setattr(attested, "edge", lambda: PROGRAM)

    def answer(asked: str) -> object:
        now[0] += 1
        return USUAL if asked == "usual" else NOT_A_BOT

    asked = new_child(monkeypatch, answer, "visitor-1")
    two = attested.HOLD + 8
    three, four = (two + 6 + waits * attested.RETRY for waits in (1, 3))
    for song in (0, 10, two, two + 12, two + 42, three - 1, three, three + 12, four):
        now[0] = START + song
        assert address.resolve(VIDEO)["stream"] == USUAL["url"]
        while attested_apart:
            runs.append(song)
            now[0] = START + song + 6
            page = PAGE.replace("attested-1", f"attested-{len(runs)}")
            monkeypatch.setattr(attested, "run", edge_run([], page, PLAYED))
            attested_apart.pop()()
    assert runs == [0, two, three, four]
    fast = ["visitor-1", "usual", "attested-1", "usual", "usual", "attested-2"]
    assert asked == [*fast, *["usual"] * 4, "attested-3", "usual", "usual"]


def test_no_refusal_undoes_another_or_a_new_visitor_and_an_unsaved_one_undoes_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dated, find, listed, swap = os.utime, os.stat, os.listdir, os.replace

    def once_edge_attested(*refusal: Any) -> None:
        attested.attest(PROGRAM)
        dated(*refusal)

    def then_refused(*names: Any) -> None:
        swap(*names)
        monkeypatch.setattr(attested.os, "replace", swap)
        assert attested.refuse("attested-1", True) and attested.refuse("newer/1", True)

    def held_in_fallback(path: Path | str, **how: Any) -> os.stat_result:
        return (disk_failed if asked and "music" in str(path) else find)(path, **how)

    monkeypatch.setattr(attested, "edge", lambda: PROGRAM)
    plant("attested-0", attested.clock() - attested.RETRY)
    assert attested.refuse("visitor-1", False)
    attested.refresh()
    assert (attested.refused(), attested.visitor()) == (False, "attested-0")
    monkeypatch.setattr(attested, "run", edge_run([], PAGE, PLAYED))
    monkeypatch.setattr(attested.os, "replace", then_refused)
    attested.attest(PROGRAM)
    assert attested.refuse("visitor-2", False)
    assert len(list(attested.place.with_name(attested.REFUSED).iterdir())) == 3
    asked = new_child(monkeypatch, {"usual": FORBIDDEN, "fresh": FAST}.get, "fresh")
    monkeypatch.setattr(attested.os, "stat", held_in_fallback)
    assert address.resolve(VIDEO)["stream"] == FAST["url"]
    assert asked == ["usual", "fresh"]
    monkeypatch.setattr(attested, "run", edge_run([], PAGE.replace("-1", "-2"), PLAYED))
    with monkeypatch.context() as held:
        held.setattr(attested.os, "replace", disk_failed)
        attested.attest(PROGRAM)
        held.setattr(attested, "clock", lambda: 0.0)
        assert attested.refused()
        held.setattr(attested.os, "listdir", disk_failed)
        assert (attested.visitor(), attested.refused()) == (None, False)
        held.setattr(attested.os, "stat", disk_failed)
        assert attested.visitor() is None
    (attested.place.with_name(attested.REFUSED) / "undeletable").mkdir()
    monkeypatch.setattr(os, "listdir", lambda at="": sorted(listed(at), reverse=True))
    monkeypatch.setattr(attested.os, "utime", once_edge_attested)
    assert attested.refuse("visitor-3", False)
    assert (attested.refused(), attested.visitor()) == (False, "attested-2")
    assert os.listdir(attested.place.with_name(attested.REFUSED)) == ["undeletable"]


def test_a_refusal_keeps_the_count_of_the_other_failures(
    monkeypatch: pytest.MonkeyPatch, slept: list[float]
) -> None:
    streams = [FORBIDDEN, USUAL, NOT_A_BOT, USUAL, FORBIDDEN, USUAL, USUAL, UNAVAILABLE]
    asked = new_child(monkeypatch, lambda _: streams.pop(0), "visitor-1")
    for _ in range(2):
        address.resolve(VIDEO)
    plant("attested-1", attested.clock())
    for _ in range(2):
        address.resolve(VIDEO)
    plant(None, 0.0)
    with pytest.raises(RuntimeError, match="Video unavailable"):
        address.resolve(VIDEO)
    assert asked == [*["visitor-1", "usual"] * 2, "attested-1", *["usual"] * 3]
    assert (attested.refused(), slept) == (True, [])


def test_with_no_edge_a_refusal_ends_with_time_and_an_unsaved_one_stays_in_its_child(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, slept: list[float]
) -> None:
    streams: dict[str, object] = {"usual": USUAL, "visitor-1": FAST}
    monkeypatch.setattr(attested, "clock", lambda: START)
    monkeypatch.setattr(attested, "edge", lambda: None)
    attested.refuse("visitor-0", False)
    asked = new_child(monkeypatch, streams.__getitem__, "visitor-1")
    for later in (3599, 3600, -3600):
        monkeypatch.setattr(attested, "clock", lambda at=START + later: at)
        address.resolve(VIDEO)
    assert asked == ["usual", "visitor-1", "visitor-1"]
    monkeypatch.setattr(attested, "place", tmp_path / "gone" / "visitor.json")
    streams["visitor-1"] = NOT_A_BOT
    for made in (os.mkdir, lambda path="", mode=0: None):
        monkeypatch.setattr(attested.os, "mkdir", made)
        asked = new_child(monkeypatch, streams.__getitem__, "visitor-1")
        for _ in range(2):
            address.resolve(VIDEO)
        assert (asked, slept) == (["visitor-1", "usual", "usual"], [])
