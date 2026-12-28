from concurrent.futures import Future, wait
from dataclasses import replace
from pathlib import Path
from threading import Event as Stop
from typing import Any
from unittest.mock import Mock

import pytest

from ritmelli.audio import run as sound
from ritmelli.audio.effects import LoadDeck
from ritmelli.audio.growing import Growing, Temporary
from ritmelli.audio.messages import Failed, Started
from ritmelli.audio.run_test import attached
from ritmelli.audio.run_test import detached as detached
from ritmelli.kernel import Event
from ritmelli.sources import children, run, standby, standby_test
from ritmelli.sources.effects import PrepareAudio, Resolved, ResolveFailed
from ritmelli.sources.run_find_test import SENT, plant_once
from ritmelli.sources.run_test import STREAM, plant_ask
from ritmelli.sources.standby_test import DECK, NEXT, REF, empty_cache

BACKUP = replace(DECK, stream_error="403")


def delayed(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    empty_cache(monkeypatch)
    return plant_once(monkeypatch)


def finish(call: tuple[Any, ...], answer: str = "audio") -> Path:
    file = Path(call[1]["folder"]) / "abcdefghijk.webm"
    file.write_bytes(b"audio")
    ref = "youtube:bbbbbbbbbbb" if answer == "wrong track" else REF
    name = str(file) if answer == "wrong name" else file.name
    call[-1]({"file": name, "hit": SENT | {"ref": ref}})
    if answer == "evicted":
        standby.kept.pop(REF).folder.cleanup()
    return file


def save_on_wait(monkeypatch: pytest.MonkeyPatch, calls: list[tuple[Any, ...]]) -> None:
    def saved(futures: list[Future[Any]], timeout: float) -> Any:
        monkeypatch.setattr(standby, "wait", wait)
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


def overlap(monkeypatch: pytest.MonkeyPatch, calls: list[tuple[Any, ...]]) -> Resolved:
    joined: list[Resolved] = []

    def join() -> Resolved:
        save_on_wait(monkeypatch, calls)
        second = standby_test.prepared(DECK)
        assert second
        joined.append(second)
        return second

    def temporary(path: Path) -> Temporary:
        assert standby.lock.locked()
        return Temporary(path)

    monkeypatch.setattr(standby.files, "Temporary", temporary)
    first = standby.audio(DECK, REF[8:], lambda: None, join)
    assert first and first.stream is joined[0].stream
    return first


def start_file(call: tuple[Any, ...]) -> Growing:
    _, request, _, progress, _ = call
    file = Path(request["folder"]) / "abcdefghijk.webm"
    file.write_bytes(b"part")
    progress(0.1)
    partial = standby_test.prepared(DECK)
    assert partial and isinstance(partial.stream, Growing)
    return partial.stream


def play_retry(
    monkeypatch: pytest.MonkeyPatch, calls: list[tuple[Any, ...]], *, during: bool
) -> None:
    _, posted = attached()
    if during:
        save_on_wait(monkeypatch, calls)
    retry = standby_test.prepared(DECK)
    assert retry and isinstance(retry.stream, Growing) != during
    sound.load_deck(LoadDeck(retry.stream, 0, False, None), posted.append)
    if not during:
        finish(calls[0])
    sound.on_event(Started(1, 0, 0.0))
    monkeypatch.setattr(children, "once", Mock(side_effect=AssertionError("offline")))


def test_undecodable_files_are_replaced(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = delayed(monkeypatch)
    _, posted = attached()
    first = overlap(monkeypatch, calls)
    sound.load_deck(LoadDeck(first.stream, 0, False, None), posted.append)
    assert standby_test.prepared(NEXT)
    assert standby_test.prepared(DECK) == first
    sound.on_event(Failed(1, "decode"))
    assert len(calls) == 1
    calls.pop()
    save_on_wait(monkeypatch, calls)
    again = standby_test.prepared(DECK)
    assert again and again != first and not Path(first.stream).exists()
    assert standby_test.prepared(DECK) == again and len(calls) == 1

    calls = delayed(monkeypatch)
    standby.prepare(PrepareAudio(REF, ""), lambda: True)
    first_download = calls.pop()
    partial = start_file(first_download)
    file = Path(partial)
    reader = partial.blocks(Stop())
    assert next(reader) == b"part"
    sound.load_deck(LoadDeck(partial, 0, False, None), posted.append)
    sound.on_event(Failed(2, "decode"))
    first_download[-1]({"file": file.name, "hit": SENT | {"ref": REF}})
    assert not calls
    standby.prepare(PrepareAudio(REF, ""), lambda: True)
    assert len(calls) == 1 and file.exists()
    reader.close()
    assert not file.exists()

    fresh = start_file(calls[0])
    sound.load_deck(LoadDeck(fresh, 0, False, None), posted.append)
    sound.on_event(Failed(3, "decode"))
    play_retry(monkeypatch, calls, during=False)
    cached = standby_test.prepared(DECK)
    assert cached and cached.stream == fresh and len(calls) == 1
