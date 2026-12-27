from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import pytest
from yt_dlp.utils import locked_file

from ritmelli.sources.youtube import address, attested
from ritmelli.sources.youtube import attested_test as edge
from ritmelli.sources.youtube.address_test import slept as slept
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart
from ritmelli.sources.youtube.fakes_test import plant_youtube_dl

START = 50_000.0


@pytest.fixture(autouse=True)
def now(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    at = [START]
    monkeypatch.setattr(attested, "clock", lambda: at[0])
    monkeypatch.setattr(attested, "edge", lambda: edge.PROGRAM)
    return at


def youtube(
    monkeypatch: pytest.MonkeyPatch,
    *trusted: str,
    other: object = edge.NOT_A_BOT,
    usual: Callable[[], object] = lambda: edge.USUAL,
) -> list[str]:
    asked: list[str] = []

    def answer(options: dict[str, Any]) -> object:
        if "extractor_args" not in options:
            asked.append("usual")
            return usual()
        [visitor] = options["extractor_args"]["youtube"]["visitor_data"]
        asked.append(visitor)
        return edge.FAST if visitor in trusted else other

    plant_youtube_dl(monkeypatch, {edge.WATCH: answer})
    return asked


def streams(songs: int) -> set[object]:
    return {address.resolve(edge.VIDEO)["stream"] for _ in range(songs)}


def test_a_refusal_and_a_run_of_edge_that_end_in_any_order_leave_the_new_visitor(
    monkeypatch: pytest.MonkeyPatch, now: list[float], attested_apart: edge.Begun
) -> None:
    monkeypatch.setattr(attested, "run", edge.edge_run([], edge.PAGE, edge.PLAYED))
    read, swap = attested.disk.read, attested.os.replace
    lock = str(attested.refusal_place.with_suffix(".lock"))

    def guarded(path: Path, target: Path | None = None) -> object:
        if target != attested.place:
            if target is not None and attested_apart:
                attested_apart.pop()()
                raise PermissionError
            with pytest.raises(BlockingIOError), locked_file(lock, "a", block=False):
                pass
        return read(path) if target is None else swap(path, target)

    for counts in (False, True):
        attested.refresh()
        assert edge.kept()["running"]
        if not counts:
            attested_apart.pop()()
        with monkeypatch.context() as meanwhile:
            meanwhile.setattr(attested.disk, "read", guarded)
            meanwhile.setattr(attested.os, "replace", guarded)
            attested.forget("visitor-1")
        assert attested.visitor() == "attested-1" and not edge.kept()["running"]
        assert not attested.refusal_stands()
        attested.refused_here = attested.NEVER
        now[0] += attested.TRUST
        assert attested.refusal_stands() == counts
        now[0] += attested.REFUSAL


def next_song(place: Path, refusal: Path, now: float) -> list[str]:
    attested.place, attested.refusal_place = place, refusal
    attested.clock = lambda: now
    attested.edge = lambda: None
    asked = youtube(pytest.MonkeyPatch(), "attested-1")
    streams(1)
    return asked


@pytest.mark.timeout(10)
def test_a_failed_read_preserves_the_refusal_and_the_next_visitor(
    monkeypatch: pytest.MonkeyPatch, now: list[float], attested_apart: edge.Begun
) -> None:
    read = attested.disk.read

    def held_once(path: Path) -> object:
        assert path == attested.place
        monkeypatch.setattr(attested.disk, "read", read)
        return attested.disk.Unreadable("held")

    for age, counts in ((attested.TRUST - 1, False), (attested.TRUST, True)):
        edge.plant("attested-2", now[0] - age)
        attested.forget("visitor-1")
        now[0] += 1
        assert attested.refusal_stands() == counts
    edge.plant("attested-1", now[0])
    for refused in ("attested-1", "visitor-1"):
        attested.forget(refused)
        attested.refused_here = attested.NEVER
        assert attested.visitor() is None
    now[0] += 1
    monkeypatch.setattr(attested.disk, "read", held_once)
    attested.forget("visitor-1")
    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as child:
        song = child.submit(next_song, attested.place, attested.refusal_place, now[0])
        assert song.result() == ["usual"]
    assert attested.visitor() is None
    monkeypatch.setattr(attested, "locked_file", edge.refused)
    attested.forget("visitor-1")
    assert attested.visitor() is None
    edge.plant("attested-2", now[0])
    attested.forget("attested-2")
    assert attested.visitor() is None
    attested.refused_here = attested.NEVER
    assert attested.visitor() == "attested-2"
    now[0] += 900
    monkeypatch.setattr(attested.disk, "read", held_once)
    attested.refresh()
    assert (attested_apart, attested.visitor()) == ([], "attested-2")


def test_where_each_visitor_is_refused_edge_waits_ten_minutes_from_the_end_of_a_run(
    monkeypatch: pytest.MonkeyPatch, now: list[float], attested_apart: edge.Begun
) -> None:
    asked = youtube(monkeypatch)
    for program, songs, edges, fast in (
        (edge.PROGRAM, (0, 10, 3608, 3620, 3650, 3700), [0, 3608], [0, 10, 3620]),
        (edge.PROGRAM, range(0, 1801, 180), [0, 720, 1440], [0, 180, 900, 1620]),
        (edge.PROGRAM, (10800, 10810, 0, 10, 20), [10800, 10], [10800, 10810, 0, 20]),
        (None, (0, 3599, 3600, 3610), [], [0, 3600]),
    ):
        monkeypatch.setattr(attested, "edge", lambda program=program: program)
        start = now[0] + 100_000
        ran: list[float] = []
        fast_asked: list[float] = []
        for at in songs:
            now[0] = start + at
            asked.clear()
            assert streams(1) == {edge.USUAL["url"]}
            fast_asked += [at] * (len(asked) - 1)
            while attested_apart:
                ran.append(at)
                now[0] += 6
                page = edge.PAGE.replace("-1", f"-{now[0]}")
                play = edge.edge_run([], page, edge.PLAYED)
                monkeypatch.setattr(attested, "run", play)
                attested_apart.pop()()
        assert (ran, fast_asked) == (edges, fast)
