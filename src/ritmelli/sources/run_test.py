import sys
from collections.abc import Mapping
from dataclasses import replace
from importlib.machinery import ModuleSpec
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from ritmelli.kernel import Emit, Event
from ritmelli.sources import children, run
from ritmelli.sources.children import SourceFailed, SourceLate, SourceQuit
from ritmelli.sources.effects import (
    FindSongs,
    Hit,
    Resolve,
    Resolved,
    ResolveFailed,
    SearchFailed,
    SearchTracks,
    SongsFailed,
    TracksFound,
    WarmSources,
)

STREAM = "https://stream.invalid/abcdefghijk"
THUMB = "https://i.ytimg.com/vi/abcdefghijk/mqdefault.jpg"
NOT_STARTED = "the planted source could not start"
LATE = "the planted source was late"
QUIT = "the planted source quit"

Asked = list[tuple[str, dict[str, Any], float]]


def plant_ask(
    monkeypatch: pytest.MonkeyPatch, *answers: object, takes: float = 0.5
) -> Asked:
    asked: Asked = []
    passed: list[float] = []
    monkeypatch.setattr(children, "clock", lambda: sum(passed))

    def planted(name: str, request: Mapping[str, Any], timeout: float) -> object:
        asked.append((name, dict(request), timeout))
        passed.append(takes)
        answer = answers[min(len(asked), len(answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def paused(seconds: float, then: Emit, args: tuple[Event]) -> SimpleNamespace:
        def start() -> None:
            passed.append(seconds)
            then(*args)

        return SimpleNamespace(start=start)

    monkeypatch.setattr(children, "ask", planted)
    monkeypatch.setattr(run, "Timer", paused)
    return asked


def resolved(ref: str) -> tuple[Resolve, list[Event]]:
    effect = Resolve(ref, lane="deck.load")
    events: list[Event] = []
    run.resolve(effect, events.append)
    while isinstance(failed := events[-1], ResolveFailed) and failed.again:
        run.resolve(failed.again, events.append)
    return effect, events


def searched() -> tuple[SearchTracks, list[Event]]:
    effect = SearchTracks("paper moons", 2, 4)
    events: list[Event] = []
    run.search_tracks(effect, events.append)
    return effect, events


def plant_source(monkeypatch: pytest.MonkeyPatch) -> None:
    source = ModuleType("ritmelli.sources.planted.source")
    source.__spec__ = ModuleSpec(source.__name__, None)
    monkeypatch.setitem(sys.modules, source.__name__, source)


def test_a_ref_of_a_source_asks_its_child_for_the_stream_for_15_s(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plant_source(monkeypatch)
    found = {"stream": STREAM, "id": "1234567890", "duration": 213.0}
    named = {"title": "Paper Moons", "channel": "Lumen Vale", "thumb": THUMB}
    asked = plant_ask(monkeypatch, found | named)
    effect, events = resolved("planted:abcdefghijk")
    assert not effect.similar and effect.on_air is None
    given = ("Paper Moons", "Lumen Vale", THUMB)
    assert events == [Resolved(effect, STREAM, "1234567890", 213.0, *given)]
    assert asked == [("planted", {"op": "resolve", "target": "abcdefghijk"}, 15.0)]


def test_a_prefix_with_no_source_fails_with_the_reason_and_asks_no_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    effect, events = resolved("mock:x")
    assert events == [ResolveFailed(effect, "no source for mock")]
    assert asked == []


def test_the_hits_of_a_search_come_back_as_hits_after_asking_youtube_for_25_s(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hit = {"ref": "youtube:abcdefghijk", "title": "Paper Moons", "thumb": THUMB}
    asked = plant_ask(monkeypatch, [hit | {"duration": 186.0, "channel": "Lumen Vale"}])
    effect, events = searched()
    found = Hit("youtube:abcdefghijk", "Paper Moons", 186.0, "Lumen Vale", THUMB)
    assert events == [TracksFound(effect, (found,))]
    request = {"op": "search", "text": "paper moons", "count": 2, "start": 4}
    assert asked == [("youtube", request, 25.0)]


def test_a_failure_of_the_child_gives_its_reason_to_a_search_and_to_a_resolve_and_says_when_it_was_late_or_quit(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    plant_source(monkeypatch)
    plant_ask(monkeypatch, SourceFailed("Sign in to confirm you're not a bot"))
    search, found = searched()
    resolve, failed = resolved("planted:abcdefghijk")
    plant_ask(monkeypatch, SourceLate(LATE))
    waited, missed = searched()
    plant_ask(monkeypatch, SourceQuit(QUIT))
    left, ended = searched()
    assert found == [SearchFailed(search, "Sign in to confirm you're not a bot")]
    assert failed == [ResolveFailed(resolve, "Sign in to confirm you're not a bot")]
    assert missed == [SearchFailed(waited, LATE, case="late")]
    assert ended == [SearchFailed(left, QUIT, case="quit")]
    assert capsys.readouterr().err.splitlines() == [
        (
            "stream: attempt 1 of 3 failed for planted:abcdefghijk:"
            " Sign in to confirm you're not a bot"
        )
    ]


def test_a_child_that_cannot_start_fails_a_search_the_songs_and_three_tries_of_a_resolve(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    plant_source(monkeypatch)
    found = {"stream": STREAM, "id": "1234567890", "duration": 213.0}
    once = plant_ask(monkeypatch, OSError(NOT_STARTED), found)
    second, played = resolved("planted:abcdefghijk")
    always = plant_ask(monkeypatch, OSError(NOT_STARTED))
    third, failed = resolved("planted:abcdefghijk")
    search, hits = searched()
    songs = FindSongs("paper moons", 3)
    sung: list[Event] = []
    run.find_songs(songs, sung.append)
    slow = plant_ask(monkeypatch, OSError(NOT_STARTED), takes=6.5)
    tight, stopped = resolved("planted:abcdefghijk")
    monkeypatch.setattr(run, "RESOLVE_TIMEOUT", 2.0)
    late = plant_ask(monkeypatch, OSError(NOT_STARTED))
    short, cut = resolved("planted:abcdefghijk")
    two = replace(second, attempt=2, until=15.0)
    assert played == [
        ResolveFailed(second, NOT_STARTED, two),
        Resolved(two, STREAM, "1234567890", 213.0),
    ]
    twice, thrice = (replace(third, attempt=n, until=15.0) for n in (2, 3))
    assert failed == [
        ResolveFailed(third, NOT_STARTED, twice),
        ResolveFailed(twice, NOT_STARTED, thrice),
        ResolveFailed(thrice, NOT_STARTED),
    ]
    last = replace(tight, attempt=2, until=15.0)
    assert stopped == [
        ResolveFailed(tight, NOT_STARTED, last),
        ResolveFailed(last, NOT_STARTED),
    ]
    late_two = replace(short, attempt=2, until=2.0)
    assert cut == [
        ResolveFailed(short, NOT_STARTED, late_two),
        ResolveFailed(late_two, NOT_STARTED),
    ]
    behind = plant_ask(monkeypatch, found)
    delayed, heard = replace(late_two, until=-1.5), list[Event]()
    run.resolve(delayed, heard.append)
    assert heard == [Resolved(delayed, STREAM, "1234567890", 213.0)]
    assert hits == [SearchFailed(search, NOT_STARTED)]
    assert sung == [SongsFailed(songs, NOT_STARTED)]
    tries = (once, always, slow, late, behind)
    waited = [[timeout for *_, timeout in asked] for asked in tries]
    assert waited == [[15, 14], [15, 14, 12, 25, 4], [15, 8], [2, 1], [1]]
    assert capsys.readouterr().err.splitlines() == [
        f"stream: attempt {n} of 3 failed for planted:abcdefghijk: {NOT_STARTED}"
        for n in (1, 1, 2, 3, 1, 2, 1, 2)
    ]


def test_warming_the_sources_warms_the_youtube_children(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    warmed: list[str] = []
    monkeypatch.setattr(children, "warm", warmed.append)
    events: list[Event] = []
    run.warm_sources(WarmSources(), events.append)
    assert (warmed, events) == (["youtube"], [])
