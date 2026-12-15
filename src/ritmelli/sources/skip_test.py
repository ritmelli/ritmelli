from concurrent.futures import Future, wait
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from ritmelli.kernel import Event
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolved, ResolveFailed
from ritmelli.sources.run_find_test import SENT, plant_once
from ritmelli.sources.run_test import STREAM, plant_ask, plant_source
from ritmelli.sources.standby_test import DECK, NEXT, REF, plant_download

BACKUP = replace(DECK, stream_error="403")


def finish(call: tuple[Any, ...]) -> Path:
    file = Path(call[1]["folder"]) / "saved.webm"
    file.write_bytes(b"audio")
    call[-1]({"file": file.name, "hit": SENT | {"ref": REF}})
    return file


def save_on_wait(monkeypatch: pytest.MonkeyPatch, calls: list[tuple[Any, ...]]) -> None:
    def saved(futures: list[Future[Any]], timeout: float) -> Any:
        finish(calls[0])
        return wait(futures, timeout=timeout)

    monkeypatch.setattr(standby, "wait", saved)


def test_a_skip_streams_while_downloading_and_a_refusal_reuses_the_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plant_download(monkeypatch, None)
    calls = plant_once(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    run.resolve(DECK, events.append)
    assert events == [Resolved(DECK, STREAM)]
    [call] = calls
    file = finish(call)
    run.resolve(BACKUP, events.append)
    assert events[1:] == [
        Resolved(BACKUP, str(file), "abcdefghijk", 186.0, "Paper Moons", "Lumen Vale")
    ]
    request = {"op": "resolve", "target": "abcdefghijk"}
    assert asked == [("youtube", request, run.RESOLVE_TIMEOUT - standby.WAIT)]
    assert len(calls) == 1


def test_a_failed_resolve_waits_for_the_same_download(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plant_download(monkeypatch, None)
    calls = plant_once(monkeypatch)
    events: list[Event] = []

    plant_ask(monkeypatch, children.SourceFailed("refused"))
    save_on_wait(monkeypatch, calls)
    run.resolve(DECK, events.append)
    [found] = events
    assert isinstance(found, Resolved)
    assert Path(found.stream).read_bytes() == b"audio"
    assert len(calls) == 1


def test_a_lost_backup_never_requests_the_refused_stream_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = plant_download(monkeypatch, b"audio")
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    run.resolve(BACKUP, events.append)
    assert events == [ResolveFailed(BACKUP, "403")]
    assert files == asked == []


def test_a_refused_stream_and_a_failed_download_report_the_refusal_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plant_download(monkeypatch, None)
    calls = plant_once(monkeypatch)
    events: list[Event] = []

    def refuse(*_args: Any) -> None:
        calls[0][-1](children.SourceFailed("download failed"))
        raise children.SourceFailed("403")

    monkeypatch.setattr(children, "ask", refuse)
    run.resolve(DECK, events.append)
    assert events == [ResolveFailed(DECK, "403")]
    assert not Path(calls[0][1]["folder"]).exists()


def test_the_transition_keeps_preparing_while_a_skip_uses_the_stream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plant_download(monkeypatch, None)
    calls = plant_once(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []

    def skip(futures: list[Future[Any]], timeout: float) -> Any:
        if not events:
            run.resolve(DECK, events.append)
            return wait(futures, timeout=0)
        finish(calls[0])
        return wait(futures, timeout=timeout)

    monkeypatch.setattr(standby, "wait", skip)
    run.resolve(NEXT, events.append)
    direct, ready = events
    assert direct == Resolved(DECK, STREAM)
    assert isinstance(ready, Resolved) and Path(ready.stream).read_bytes() == b"audio"
    assert len(calls) == len(asked) == 1


def test_recommendations_from_other_sources_keep_their_own_resolver(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plant_source(monkeypatch)
    files = plant_download(monkeypatch, b"audio")
    plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    other = replace(DECK, ref="planted:abcdefghijk")
    run.resolve(other, events.append)
    assert events == [Resolved(other, STREAM)]
    assert files == []
