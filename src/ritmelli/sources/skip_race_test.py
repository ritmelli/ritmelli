from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from ritmelli.kernel import Event
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolved, ResolveFailed
from ritmelli.sources.run_find_test import SENT, plant_once
from ritmelli.sources.run_test import STREAM, plant_ask
from ritmelli.sources.skip_test import BACKUP, finish
from ritmelli.sources.standby_test import DECK, REF, plant_download


@pytest.mark.parametrize("answer", ("audio", "wrong track", "wrong name", "missing"))
def test_the_download_finishes_while_the_deck_asks_for_the_stream(
    monkeypatch: pytest.MonkeyPatch, answer: str
) -> None:
    plant_download(monkeypatch, None)
    calls = plant_once(monkeypatch)
    events: list[Event] = []

    def found(*_args: Any) -> dict[str, str]:
        [call] = calls
        path = Path(call[1]["folder"]) / "saved.webm"
        if answer != "missing":
            path.write_bytes(b"audio")
        ref = "youtube:bbbbbbbbbbb" if answer == "wrong track" else REF
        name = str(path) if answer == "wrong name" else path.name
        call[-1]({"file": name, "hit": SENT | {"ref": ref}})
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


def test_a_drop_before_the_file_is_ready_waits_within_the_original_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plant_download(monkeypatch, None)
    calls = plant_once(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    run.resolve(DECK, events.append)
    monkeypatch.setattr(children, "clock", lambda: standby.WAIT)
    run.resolve(BACKUP, events.append)
    assert events == [
        Resolved(DECK, STREAM),
        ResolveFailed(BACKUP, "autoplay file unavailable"),
    ]
    file = finish(calls[0])
    run.resolve(DECK, events.append)
    assert isinstance(events[-1], Resolved) and events[-1].stream == str(file)
    assert len(calls) == len(asked) == 1


def test_a_source_retry_still_asks_for_a_stream_with_the_time_left(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = plant_download(monkeypatch, b"audio")
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    again = replace(BACKUP, until=0.5)
    run.resolve(again, events.append)
    assert events == [Resolved(again, STREAM)]
    assert files == []
    assert asked[0][-1] == 1
