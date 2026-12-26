from collections.abc import Callable, Iterator
from itertools import chain, repeat
from typing import Any

import pytest

from ritmelli.sources.youtube import address, attested
from ritmelli.sources.youtube.address_test import FORBIDDEN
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
from ritmelli.sources.youtube.fakes_test import FakeMusic, plant_music, plant_youtube_dl
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart

START = 50_000.0
ANSWERS = repeat(USUAL)


@pytest.fixture(autouse=True)
def now(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    at = [START]
    monkeypatch.setattr(attested, "clock", lambda: at[0])
    monkeypatch.setattr(attested, "edge", lambda: PROGRAM)
    return at


def youtube(
    monkeypatch: pytest.MonkeyPatch,
    *trusted: str,
    usual: Iterator[object] = ANSWERS,
) -> list[str]:
    asked: list[str] = []

    def by_visitor(options: dict[str, Any]) -> object:
        fast = options.get("extractor_args")
        if fast is None:
            return next(usual)
        [visitor] = fast["youtube"]["visitor_data"]
        asked.append(visitor)
        return FAST if visitor in trusted else NOT_A_BOT

    plant_youtube_dl(monkeypatch, {WATCH: by_visitor})
    return asked


def streams(songs: int) -> set[object]:
    return {address.resolve(VIDEO)["stream"] for _ in range(songs)}


def test_a_refusal_holds_in_every_child_until_edge_attests_a_new_visitor(
    monkeypatch: pytest.MonkeyPatch,
    now: list[float],
    attested_apart: list[Callable[[], None]],
) -> None:
    asked = youtube(monkeypatch, "attested-1")
    assert streams(2) == {USUAL["url"]}
    assert kept()["running"]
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
    now[0] += attested.TRUST
    attested.refresh()
    began = {"visitor": None, "at": now[0], "running": True, "refused": 0.0}
    assert kept() == began
    assert streams(1) == {USUAL["url"]}
    assert asked[3:] == ["visitor-1"]


def test_a_refusal_counts_unless_another_visitor_replaced_the_refused_one(
    now: list[float],
) -> None:
    assert attested.forget("visitor-1")
    noted = {"visitor": None, "at": 0.0, "running": False, "refused": START}
    assert kept() == noted
    plant("attested-2", START)
    before = kept()
    now[0] += attested.TRUST - 1
    assert attested.forget("attested-1")
    assert kept() == before
    now[0] += 1
    assert attested.forget("visitor-1")
    assert (kept()["visitor"], kept()["refused"]) == (None, now[0])


def test_where_each_visitor_is_refused_edge_and_the_fast_stream_wait_between_two_runs(
    monkeypatch: pytest.MonkeyPatch,
    now: list[float],
    attested_apart: list[Callable[[], None]],
) -> None:
    asked = youtube(monkeypatch)
    monkeypatch.setattr(attested, "run", edge_run([], PAGE, PLAYED))
    edges: list[float] = []
    fast: list[float] = []
    for at in range(0, int(attested.RETRY) + 90, 30):
        now[0] = START + at
        before = len(asked)
        assert streams(1) == {USUAL["url"]}
        fast += [at] * (len(asked) - before)
        while attested_apart:
            edges.append(at)
            attested_apart.pop()()
    assert edges == [0, attested.RETRY + 30]
    assert fast == [0, 30, attested.RETRY + 60]


def test_a_song_refused_on_the_usual_stream_too_asks_the_fast_one_once(
    monkeypatch: pytest.MonkeyPatch, slept: list[float], now: list[float]
) -> None:
    plant_music(monkeypatch, *(FakeMusic(f"visitor-{n}", {}) for n in range(1, 4)))
    usual = iter([*[NOT_A_BOT] * 3, FORBIDDEN, *[NOT_A_BOT] * 4, USUAL])
    asked = youtube(monkeypatch, "visitor-2", "attested-1", usual=usual)
    with pytest.raises(RuntimeError, match="not a bot"):
        streams(1)
    assert (asked, len(slept)) == (["visitor-1"], 2)
    assert streams(1) == {FAST["url"]}
    assert len(slept) == 4
    assert streams(1) == {FAST["url"]}
    assert asked == ["visitor-1", "visitor-2", "visitor-2"]
    plant("attested-1", now[0])
    assert streams(1) == {FAST["url"]}
    now[0] += attested.TRUST
    assert streams(1) == {FAST["url"]}
    plant("attested-2", now[0])
    assert streams(1) == {USUAL["url"]}
    assert asked[3:] == ["attested-1", "visitor-2", "attested-2"]
    usual = chain([NOT_A_BOT, USUAL], repeat(NOT_A_BOT))
    asked = youtube(monkeypatch, "visitor-3", usual=usual)
    assert streams(1) == {USUAL["url"]}
    assert streams(1) == {FAST["url"]}
    monkeypatch.setattr(address, "breaker", int(address.TRIP))
    with pytest.raises(RuntimeError, match="not a bot"):
        streams(1)
    assert asked == ["visitor-2", "visitor-3"]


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
    monkeypatch: pytest.MonkeyPatch, now: list[float]
) -> None:
    asked = youtube(monkeypatch)
    assert streams(1) == {USUAL["url"]}
    attested.place.write_text("{", encoding="utf-8")
    now[0] += attested.REFUSAL - 1
    assert streams(1) == {USUAL["url"]}
    assert asked == ["visitor-1"]
    now[0] += 1
    assert streams(1) == {USUAL["url"]}
    monkeypatch.setattr(attested, "run", edge_run([], PAGE, PLAYED))
    attested.attest(PROGRAM)
    written = {"visitor": "attested-1", "at": now[0], "running": False}
    assert kept() == written | {"refused": 0.0}
    assert streams(1) == {USUAL["url"]}
    assert asked == ["visitor-1"] * 2
    monkeypatch.setattr(address, "breaker", 0)
    monkeypatch.setattr(attested.disk, "TRIES", 1)
    monkeypatch.setattr(attested.os, "replace", refused)
    assert streams(2) == {USUAL["url"]}
    assert asked[2:] == ["attested-1"]
