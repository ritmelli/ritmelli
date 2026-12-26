import json
from collections.abc import Callable
from typing import Any

import pytest

from ritmelli.sources.youtube import address, attested
from ritmelli.sources.youtube.address_test import slept as slept
from ritmelli.sources.youtube.attested_test import (
    FAST,
    NOT_A_BOT,
    PAGE,
    PLAYED,
    PROGRAM,
    USUAL,
    VIDEO,
    WATCH,
    edge_run,
    kept,
    plant,
    refused,
)
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart
from ritmelli.sources.youtube.fakes_test import plant_youtube_dl

START = 50_000.0


@pytest.fixture(autouse=True)
def now(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    at = [START]
    monkeypatch.setattr(attested, "clock", lambda: at[0])
    monkeypatch.setattr(attested, "edge", lambda: PROGRAM)
    return at


def youtube(monkeypatch: pytest.MonkeyPatch, trusted: str | None = None) -> list[str]:
    asked: list[str] = []

    def by_visitor(options: dict[str, Any]) -> object:
        fast = options.get("extractor_args")
        if fast is None:
            return USUAL
        [visitor] = fast["youtube"]["visitor_data"]
        asked.append(visitor)
        return FAST if visitor == trusted else NOT_A_BOT

    plant_youtube_dl(monkeypatch, {WATCH: by_visitor})
    return asked


def streams(songs: int) -> set[object]:
    return {address.resolve(VIDEO)["stream"] for _ in range(songs)}


def test_a_refusal_holds_in_every_child_until_edge_attests_a_new_visitor(
    monkeypatch: pytest.MonkeyPatch,
    now: list[float],
    attested_apart: list[Callable[[], None]],
) -> None:
    asked = youtube(monkeypatch, trusted="attested-1")
    assert streams(2) == {USUAL["url"]}
    children = [address.breaker, 0]
    monkeypatch.setattr(address, "breaker", children[1])
    assert streams(1) == {USUAL["url"]}
    assert asked == ["visitor-1"]
    now[0] += 6
    monkeypatch.setattr(attested, "run", edge_run([], PAGE, PLAYED))
    [attest] = attested_apart
    attest()
    for memory in children:
        monkeypatch.setattr(address, "breaker", memory)
        assert streams(1) == {FAST["url"]}
    assert asked == ["visitor-1", "attested-1", "attested-1"]


def test_a_refusal_counts_unless_another_visitor_replaced_the_refused_one(
    now: list[float],
) -> None:
    assert attested.forget("visitor-1")
    noted = {"visitor": None, "at": 0.0, "running": False, "refused": START}
    assert kept() == noted
    plant("attested-2", START)
    before = kept()
    now[0] += 2399
    assert attested.forget("attested-1")
    assert kept() == before
    now[0] += 1
    assert attested.forget("visitor-1")
    assert (kept()["visitor"], kept()["refused"]) == (None, now[0])


def test_where_each_visitor_is_refused_edge_and_the_fast_stream_run_once_in_ten_minutes(
    monkeypatch: pytest.MonkeyPatch,
    now: list[float],
    attested_apart: list[Callable[[], None]],
) -> None:
    asked = youtube(monkeypatch)
    monkeypatch.setattr(attested, "run", edge_run([], PAGE, PLAYED))
    edges: list[float] = []
    fast: list[float] = []
    for song in range(70):
        now[0] = START + song * 30
        before = len(asked)
        assert streams(1) == {USUAL["url"]}
        fast += [now[0] - START] * (len(asked) - before)
        while attested_apart:
            edges.append(now[0] - START)
            attested_apart.pop()()
    assert edges == [0, 630, 1260, 1890]
    assert fast == [0, 30, 660, 1290, 1920]


def test_a_visitor_that_lasted_or_the_first_one_refused_is_replaced_at_once(
    now: list[float],
) -> None:
    def next_attestation(lasted: float, since: float) -> float:
        at, before = START - lasted, START - since
        young = {"visitor": "attested-1", "at": at, "running": False, "refused": before}
        attested.place.write_text(json.dumps(young), encoding="utf-8")
        assert attested.forget("attested-1")
        assert attested.forget("attested-1")
        return kept()["at"]

    assert next_attestation(lasted=599, since=3599) == START
    assert next_attestation(lasted=600, since=3599) == 0.0
    assert next_attestation(lasted=599, since=3600) == 0.0


def test_with_no_new_visitor_the_fast_stream_is_asked_once_more_an_hour_later(
    monkeypatch: pytest.MonkeyPatch,
    now: list[float],
    attested_apart: list[Callable[[], None]],
) -> None:
    asked = youtube(monkeypatch)
    assert streams(1) == {USUAL["url"]}
    attested_apart.pop()()
    now[0] += 3599
    assert streams(1) == {USUAL["url"]}
    assert asked == ["visitor-1"]
    now[0] += 1
    assert streams(2) == {USUAL["url"]}
    assert asked == ["visitor-1"] * 2


def test_a_child_refused_with_the_file_broken_or_held_does_not_ask_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = youtube(monkeypatch)
    attested.place.write_text("{", encoding="utf-8")
    assert streams(2) == {USUAL["url"]}
    assert asked == ["visitor-1"]
    monkeypatch.setattr(attested, "run", edge_run([], PAGE, PLAYED))
    attested.attest(PROGRAM)
    written = {"visitor": "attested-1", "at": START, "running": False}
    assert kept() == written | {"refused": 0.0}
    monkeypatch.setattr(address, "breaker", 0)
    monkeypatch.setattr(attested.disk, "TRIES", 1)
    monkeypatch.setattr(attested.os, "replace", refused)
    assert streams(2) == {USUAL["url"]}
    assert asked == ["visitor-1", "attested-1"]
