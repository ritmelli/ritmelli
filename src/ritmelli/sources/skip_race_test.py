from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from ritmelli.kernel import Event
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolved, ResolveFailed
from ritmelli.sources.run_test import STREAM, plant_ask
from ritmelli.sources.skip_test import BACKUP, delayed, finish
from ritmelli.sources.standby_test import DECK, plant_download


@pytest.mark.parametrize("saved", (True, False))
def test_the_download_finishes_while_the_deck_asks_for_the_stream(
    monkeypatch: pytest.MonkeyPatch, saved: bool
) -> None:
    calls = delayed(monkeypatch)
    events: list[Event] = []

    def found(*_args: Any) -> dict[str, str]:
        if saved:
            finish(calls[0])
        else:
            calls[0][-1](children.SourceFailed("download failed"))
        return {"stream": STREAM}

    monkeypatch.setattr(children, "ask", found)
    run.resolve(DECK, events.append)
    [event] = events
    assert isinstance(event, Resolved)
    if saved:
        assert Path(event.stream).read_bytes() == b"audio"
    else:
        assert event.stream == STREAM
        assert not Path(calls[0][1]["folder"]).exists()


def test_a_backup_keeps_the_skip_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = delayed(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    run.resolve(DECK, events.append)
    monkeypatch.setattr(children, "clock", lambda: standby.WAIT)
    run.resolve(BACKUP, events.append)
    assert events == [Resolved(DECK, STREAM), ResolveFailed(BACKUP, "403")]
    file = finish(calls[0])
    run.resolve(DECK, events.append)
    assert isinstance(events[-1], Resolved) and events[-1].stream == str(file)
    assert len(calls) == len(asked) == 1


def test_a_retry_uses_the_time_left(monkeypatch: pytest.MonkeyPatch) -> None:
    files = plant_download(monkeypatch, b"audio")
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    again = replace(DECK, attempt=2, until=0.5)
    run.resolve(again, events.append)
    assert events == [Resolved(again, STREAM)]
    assert files == []
    assert asked[0][-1] == 1
