from pathlib import Path

import pytest

from ritmelli.kernel import Event
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolved
from ritmelli.sources.run_test import STREAM, plant_ask
from ritmelli.sources.skip_test import BACKUP, delayed, save_on_wait
from ritmelli.sources.standby_test import DECK, NEXT, plant_download


def stopped() -> None:
    raise children.SourceFailed("stopped")


def test_a_refusal_joins_a_new_download(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = delayed(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    assert standby.audio(NEXT, "abcdefghijk", stopped) is None
    save_on_wait(monkeypatch, calls)
    run.resolve(BACKUP, events.append)
    [ready] = events
    assert isinstance(ready, Resolved) and Path(ready.stream).read_bytes() == b"audio"
    assert asked == [] and len(calls) == 1


def test_an_early_end_waits_for_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = delayed(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    run.resolve(DECK, events.append)
    save_on_wait(monkeypatch, calls)
    run.resolve(DECK, events.append)
    started, resumed = events
    assert started == Resolved(DECK, STREAM)
    assert isinstance(resumed, Resolved) and Path(resumed.stream).is_file()
    assert len(asked) == len(calls) == 1


def test_a_stop_prevents_the_stream_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = delayed(monkeypatch)
    assert standby.audio(DECK, "abcdefghijk", stopped, pytest.fail) is None
    assert len(calls) == 1


def test_a_canceled_plan_keeps_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    files = plant_download(monkeypatch, b"audio")
    assert standby.audio(DECK, "abcdefghijk", lambda: None) is not None
    assert standby.audio(NEXT, "abcdefghijk", stopped) is None
    assert files[0].is_file()
