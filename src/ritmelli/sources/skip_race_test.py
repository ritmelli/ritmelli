from pathlib import Path
from typing import Any

import pytest

from ritmelli.kernel import Event
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolved, ResolveFailed
from ritmelli.sources.run_test import STREAM, plant_ask
from ritmelli.sources.skip_test import BACKUP, delayed, finish
from ritmelli.sources.standby_test import DECK


@pytest.mark.parametrize("answer", ("audio", "wrong track", "wrong name", "evicted"))
def test_the_download_finishes_while_the_deck_asks_for_the_stream(
    monkeypatch: pytest.MonkeyPatch, answer: str
) -> None:
    calls = delayed(monkeypatch)
    events: list[Event] = []

    def found(*_args: Any) -> dict[str, str]:
        finish(calls[0], answer)
        return {"stream": STREAM}

    monkeypatch.setattr(children, "ask", found)
    run.resolve(DECK, events.append)
    [event] = events
    assert isinstance(event, Resolved)
    if answer == "audio":
        assert Path(event.stream).read_bytes() == b"audio"
    else:
        assert event.stream == STREAM
        assert not Path(calls[0][1]["folder"]).exists()
        run.resolve(BACKUP, events.append)
        assert events[-1] == ResolveFailed(BACKUP, "403") and len(calls) == 1


@pytest.mark.parametrize("late", (True, False))
def test_skip_deadline(monkeypatch: pytest.MonkeyPatch, late: bool) -> None:
    calls = delayed(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    run.resolve(DECK, events.append)
    assert events == [Resolved(DECK, STREAM)]
    if late:
        monkeypatch.setattr(children, "clock", lambda: standby.WAIT)
        run.resolve(BACKUP, events.append)
        assert events[-1] == ResolveFailed(BACKUP, "403")
    file = finish(calls[0])
    run.resolve(DECK if late else BACKUP, events.append)
    assert isinstance(events[-1], Resolved) and events[-1].stream == str(file)
    request = {"op": "resolve", "target": "abcdefghijk"}
    assert asked == [("youtube", request, run.RESOLVE_TIMEOUT - standby.WAIT)]
    assert len(calls) == 1
