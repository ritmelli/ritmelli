from concurrent.futures import Future, wait
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from ritmelli.kernel import Event
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolved, ResolveFailed
from ritmelli.sources.run_find_test import SENT, plant_once
from ritmelli.sources.run_test import STREAM, plant_ask
from ritmelli.sources.standby_test import DECK, NEXT, REF, empty_cache, plant_download

BACKUP = replace(DECK, stream_error="403")
CHOSEN = replace(BACKUP, similar=False)


def delayed(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    empty_cache(monkeypatch)
    return plant_once(monkeypatch)


def finish(call: tuple[Any, ...], answer: str = "audio") -> Path:
    file = Path(call[1]["folder"]) / "saved.webm"
    file.write_bytes(b"audio")
    ref = "youtube:bbbbbbbbbbb" if answer == "wrong track" else REF
    name = str(file) if answer == "wrong name" else file.name
    call[-1]({"file": name, "hit": SENT | {"ref": ref}})
    if answer == "evicted":
        standby.kept.pop(REF).folder.cleanup()
    return file


def save_on_wait(monkeypatch: pytest.MonkeyPatch, calls: list[tuple[Any, ...]]) -> None:
    def saved(futures: list[Future[Any]], timeout: float) -> Any:
        finish(calls[0])
        return wait(futures, timeout=timeout)

    monkeypatch.setattr(standby, "wait", saved)


def test_a_failed_lookup_waits_for_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = delayed(monkeypatch)
    events: list[Event] = []
    plant_ask(monkeypatch, children.SourceFailed("refused"))
    save_on_wait(monkeypatch, calls)
    run.resolve(DECK, events.append)
    [found] = events
    assert isinstance(found, Resolved) and Path(found.stream).read_bytes() == b"audio"
    assert len(calls) == 1


def test_both_failures_report_one_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = delayed(monkeypatch)
    events: list[Event] = []

    def refuse(*_args: Any) -> None:
        calls[0][-1](children.SourceFailed("download failed"))
        raise children.SourceFailed("403")

    monkeypatch.setattr(children, "ask", refuse)
    run.resolve(DECK, events.append)
    assert events == [ResolveFailed(DECK, "403")]
    assert not Path(calls[0][1]["folder"]).exists()


def test_a_chosen_track_refused_twice_reports_its_stream(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    files = plant_download(monkeypatch, None)
    events: list[Event] = []
    run.resolve(CHOSEN, events.append)
    assert events == [ResolveFailed(CHOSEN, "403")]
    assert len(files) == 1 and not files[0].parent.exists()
    assert "backup: SourceFailed preparing abcdefghijk" in capsys.readouterr().err


@pytest.mark.parametrize("prior", ("planning", "canceled", "refused"))
def test_skip_during_a_wait(monkeypatch: pytest.MonkeyPatch, prior: str) -> None:
    calls = delayed(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []

    def skip(futures: list[Future[Any]], timeout: float) -> Any:
        monkeypatch.setattr(standby, "wait", wait)
        run.resolve(DECK, events.append)
        finish(calls[0])
        return wait(futures, timeout=timeout)

    def wanted() -> None:
        if prior == "canceled" and events:
            raise children.SourceFailed("stopped")

    if prior == "refused":
        run.resolve(DECK, events.append)
    monkeypatch.setattr(standby, "wait", skip)
    request = BACKUP if prior == "refused" else NEXT
    ready = standby.audio(request, "abcdefghijk", wanted)
    assert events == [Resolved(DECK, STREAM)] * (2 if prior == "refused" else 1)
    assert (ready is None) == (prior == "canceled")
    if prior != "planning":
        ready = standby.audio(DECK, "abcdefghijk", lambda: None, retrying=True)
    assert isinstance(ready, Resolved) and Path(ready.stream).read_bytes() == b"audio"
    assert len(calls) == 1 and len(asked) == len(events)
