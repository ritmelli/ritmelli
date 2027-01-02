import os
from pathlib import Path
from typing import Any

import pytest

from ritmelli.sources.youtube import address, attested, client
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


def test_a_song_asks_a_refused_fast_stream_once_after_the_usual_one_fails(
    monkeypatch: pytest.MonkeyPatch, slept: list[float]
) -> None:
    songs = [
        [("1", NOT_A_BOT), ("usual", USUAL)],
        [("usual", FORBIDDEN), ("2", FAST)],
        [("usual", FORBIDDEN), ("2", FORBIDDEN), ("usual", USUAL)],
        [("usual", UNAVAILABLE), ("3", FAST)],
        *[[("usual", UNAVAILABLE), ("3", UNAVAILABLE)]] * 2,
        [("usual", UNAVAILABLE), ("3", FORBIDDEN)],
        [("usual", UNAVAILABLE), ("3", NOT_A_BOT)],
        [("usual", FORBIDDEN), ("4", FORBIDDEN), ("usual", UNAVAILABLE)],
        [("usual", UNAVAILABLE)],
    ]
    requests = [request for song in songs for request in song]
    answers = iter([answer for _, answer in requests])
    asked = new_child(monkeypatch, lambda _: next(answers), *"1234")
    monkeypatch.setattr(address, "breaker", 1)
    given = [address.resolve(VIDEO)["stream"] for _ in range(4)]
    assert given == [USUAL["url"], FAST["url"], USUAL["url"], FAST["url"]]
    for _ in songs[4:]:
        with pytest.raises(RuntimeError, match="Video unavailable"):
            address.resolve(VIDEO)
    assert asked == [way for way, _ in requests]
    assert slept == [address.PAUSE] * 8
    assert len(list(attested.place.with_name(attested.REFUSED).iterdir())) == 1


def test_an_own_visitor_goes_before_a_new_one(monkeypatch: pytest.MonkeyPatch) -> None:
    def answer(n: int, asked: str) -> object:
        plant(f"new{n}", attested.clock())
        return FAST if "new" in asked else FORBIDDEN if asked == "own3" else NOT_A_BOT

    songs = "own1 usual usual usual", "usual own2 usual usual", "usual own3 usual usual"
    for n, song in enumerate(songs, 1):
        asked = new_child(monkeypatch, lambda way, n=n: answer(n, way), f"own{n}")
        with pytest.raises(RuntimeError, match="not a bot"):
            address.resolve(VIDEO)
        assert address.resolve(VIDEO)["stream"] == FAST["url"]
        assert attested.refuse(asked[-1], True) and asked == [*song.split(), f"new{n}"]
    for n, none in enumerate(([], [""]), 4):
        asked = new_child(monkeypatch, lambda way, n=n: answer(n, way), *none)
        assert address.resolve(VIDEO)["stream"] == FAST["url"]
        assert attested.refuse(asked[-1], True) and asked == ["usual", f"new{n}"]


def test_while_youtube_refuses_each_visitor_edge_waits_between_two_runs(
    monkeypatch: pytest.MonkeyPatch, attested_apart: Begun
) -> None:
    def answer(asked: str) -> object:
        now[0] += 1
        return USUAL if asked == "usual" else NOT_A_BOT

    start, now, runs = 2e9, [2e9], list[float]()
    monkeypatch.setattr(attested, "clock", lambda: now[0])
    monkeypatch.setattr(attested, "edge", lambda: PROGRAM)
    asked = new_child(monkeypatch, answer, "visitor-1")
    two = attested.HOLD + 8
    three, four = (two + 6 + waits * attested.RETRY for waits in (1, 3))
    for song in (0, 10, two, two + 12, two + 42, three - 1, three, three + 12, four):
        now[0] = start + song
        assert address.resolve(VIDEO)["stream"] == USUAL["url"]
        while attested_apart:
            runs.append(song)
            now[0] = start + song + 6
            page = PAGE.replace("attested-1", f"attested-{len(runs)}")
            monkeypatch.setattr(attested, "run", edge_run([], page, PLAYED))
            attested_apart.pop()()
    assert runs == [0, two, three, four]
    fast = ["visitor-1", "usual", "attested-1", "usual", "usual", "attested-2"]
    assert asked == [*fast, *["usual"] * 4, "attested-3", "usual", "usual"]


def test_no_refusal_undoes_another_or_a_new_visitor_and_an_unsaved_one_undoes_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def once_edge_attested(*refusal: Any) -> None:
        attested.attest(PROGRAM)
        dated(*refusal)

    def then_refused(*names: Any) -> None:
        swap(*names)
        monkeypatch.setattr(attested.os, "replace", swap)
        assert attested.refuse("attested-1", True) and attested.refuse("newer/1", True)

    def music_held(path: Path | str, **how: Any) -> os.stat_result:
        return (disk_failed if "music" in str(path) else find)(path, **how)

    dated, find, listed, swap = os.utime, os.stat, os.listdir, os.replace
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
    monkeypatch.setattr(attested.os, "stat", music_held)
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


def test_a_refusal_leaves_others_their_visitor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(attested, "clock", lambda: 0.0)
    monkeypatch.setattr(attested, "edge", lambda: None)
    attested.refuse("refused", False)
    asked = new_child(monkeypatch, {"usual": FORBIDDEN, "good": FAST}.get, "", "good")
    for now in (3599, -3600, 3599, 3600):
        monkeypatch.setattr(attested, "clock", lambda at=now: at)
        address.resolve(VIDEO)
    assert (asked, len(client.kept_ydls)) == (["usual", "good", "good"] * 2, 1)


def test_with_no_edge_a_refusal_that_cannot_be_saved_stays_in_its_child(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, slept: list[float]
) -> None:
    monkeypatch.setattr(attested, "edge", lambda: None)
    monkeypatch.setattr(attested, "place", tmp_path / "gone" / "visitor.json")
    for made in (os.mkdir, lambda path="", mode=0: None):
        monkeypatch.setattr(attested.os, "mkdir", made)
        asked = new_child(monkeypatch, {"usual": USUAL, "1": NOT_A_BOT}.get, "1", "2")
        for _ in range(2):
            address.resolve(VIDEO)
        assert (asked, slept, client.kept_music) == (["1", *["usual"] * 2], [], None)
