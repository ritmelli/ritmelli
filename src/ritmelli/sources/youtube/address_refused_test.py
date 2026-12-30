from pathlib import Path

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
    edge_run,
    new_child,
    plant,
)
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart

START = 2_000_000_000.0


def test_a_song_asks_a_refused_fast_stream_once_after_the_usual_one_fails(
    monkeypatch: pytest.MonkeyPatch, slept: list[float]
) -> None:
    answers = iter([NOT_A_BOT, USUAL, FORBIDDEN, FAST, UNAVAILABLE, FAST])
    visitors = [f"visitor-{n}" for n in range(1, 5)]
    asked = new_child(monkeypatch, lambda _: next(answers, UNAVAILABLE), *visitors)
    streams = [address.resolve(VIDEO)["stream"] for _ in range(3)]
    assert streams == [USUAL["url"], FAST["url"], FAST["url"]]
    with pytest.raises(RuntimeError, match="Video unavailable"):
        address.resolve(VIDEO)
    played = ["visitor-1", "usual", "usual", "visitor-2", "usual", "visitor-3"]
    assert asked == [*played, "usual", "visitor-4", "usual"]
    assert slept == [1.0, 1.0, 1.0]


def test_a_visitor_attested_during_a_song_that_was_refused_waits_for_the_next_song(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    coming = iter(["attested-1", "attested-2"])

    def answer(asked: str) -> object:
        if asked.startswith("visitor"):
            plant(next(coming), attested.clock())
        return FAST if asked.startswith("attested") else NOT_A_BOT

    first = new_child(monkeypatch, answer, "visitor-1")
    with pytest.raises(RuntimeError, match="not a bot"):
        address.resolve(VIDEO)
    assert address.resolve(VIDEO)["stream"] == FAST["url"]
    assert first == ["visitor-1", "usual", "usual", "usual", "attested-1"]
    attested.refuse("attested-1", True)
    second = new_child(monkeypatch, answer, "visitor-3")
    with pytest.raises(RuntimeError, match="not a bot"):
        address.resolve(VIDEO)
    assert address.resolve(VIDEO)["stream"] == FAST["url"]
    assert second == ["usual", "visitor-3", "usual", "usual", "attested-2"]


def test_while_youtube_refuses_each_visitor_edge_runs_once_in_ten_minutes(
    monkeypatch: pytest.MonkeyPatch, attested_apart: Begun
) -> None:
    now, runs = [START], list[int]()
    monkeypatch.setattr(attested, "clock", lambda: now[0])
    monkeypatch.setattr(attested, "edge", lambda: PROGRAM)

    def answer(asked: str) -> object:
        now[0] += 1
        return USUAL if asked == "usual" else NOT_A_BOT

    asked = new_child(monkeypatch, answer, "visitor-1")
    for song in (0, 10, 3608, 3620, 3650, 4213, 4214):
        now[0] = START + song
        assert address.resolve(VIDEO)["stream"] == USUAL["url"]
        for attestation in attested_apart:
            runs.append(song)
            now[0] = START + song + 6
            page = PAGE.replace("attested-1", f"attested-{len(runs)}")
            monkeypatch.setattr(attested, "run", edge_run([], page, PLAYED))
            attestation()
        attested_apart.clear()
    assert runs == [0, 3608, 4214]
    fast = ["visitor-1", "usual", "attested-1", "usual", "usual", "attested-2"]
    assert asked == [*fast, "usual", "usual", "usual", "usual"]


def test_no_refusal_undoes_another_one_or_a_new_visitor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plant("attested-1", attested.clock())
    assert attested.refuse("visitor-1", False)
    assert (attested.refused(), attested.visitor()) == (False, "attested-1")
    assert attested.refuse("attested-1", True)
    assert attested.refuse("visitor-2", False)
    assert len(list(attested.place.with_name(attested.REFUSED).iterdir())) == 2
    streams = {"usual": FORBIDDEN, "visitor-3": FAST}
    asked = new_child(monkeypatch, streams.__getitem__, "visitor-3")
    assert address.resolve(VIDEO)["stream"] == FAST["url"]
    assert asked == ["usual", "visitor-3"]
    monkeypatch.setattr(attested, "run", edge_run([], PAGE, PLAYED))
    attested.attest(PROGRAM)
    assert (attested.refused(), attested.visitor()) == (True, None)


def test_a_refusal_keeps_the_count_of_the_other_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fast = iter([FORBIDDEN, NOT_A_BOT, FORBIDDEN])
    usual = iter([USUAL] * 4)

    def answer(asked: str) -> object:
        return next(usual, UNAVAILABLE) if asked == "usual" else next(fast)

    asked = new_child(monkeypatch, answer, "visitor-1")
    for _ in range(2):
        address.resolve(VIDEO)
    plant("attested-1", attested.clock())
    for _ in range(2):
        address.resolve(VIDEO)
    with pytest.raises(RuntimeError, match="Video unavailable"):
        address.resolve(VIDEO)
    refused = ["visitor-1", "usual", "visitor-1", "usual"]
    assert asked == [*refused, "attested-1", "usual", "usual", "usual"]


def test_with_no_edge_a_refusal_holds_an_hour_and_an_unsaved_one_in_its_child(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, slept: list[float]
) -> None:
    now = [START]
    streams: dict[str, object] = {"usual": USUAL, "visitor-1": FAST}
    monkeypatch.setattr(attested, "clock", lambda: now[0])
    monkeypatch.setattr(attested, "edge", lambda: None)
    attested.refuse("visitor-0", False)
    asked = new_child(monkeypatch, streams.__getitem__, "visitor-1")
    for later in (3599, 3600, -3600):
        now[0] = START + later
        address.resolve(VIDEO)
    assert asked == ["usual", "visitor-1", "visitor-1"]
    monkeypatch.setattr(attested, "place", tmp_path / "gone" / "visitor.json")
    streams["visitor-1"] = NOT_A_BOT
    asked = new_child(monkeypatch, streams.__getitem__, "visitor-1")
    for _ in range(2):
        address.resolve(VIDEO)
    assert (asked, slept) == (["visitor-1", "usual", "usual"], [])
