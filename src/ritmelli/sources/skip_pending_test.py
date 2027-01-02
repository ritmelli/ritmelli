from pathlib import Path

import pytest

import ritmelli.features
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Event
from ritmelli.kernel.command import discover
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_similar_test import LOADING
from ritmelli.sources.run_test import STREAM, plant_ask
from ritmelli.sources.skip_test import BACKUP, delayed, save_on_wait
from ritmelli.sources.standby_test import DECK, NEXT, plant_download


def stopped() -> None:
    raise children.SourceFailed("stopped")


@pytest.mark.parametrize("requesting", (NEXT, DECK))
def test_a_stop_leaves_the_download_for_a_later_refusal(
    monkeypatch: pytest.MonkeyPatch, requesting: Resolve
) -> None:
    calls = delayed(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    assert (
        standby.audio(requesting, "abcdefghijk", stopped, pytest.fail, retrying=False)
        is None
    )
    save_on_wait(monkeypatch, calls)
    run.resolve(BACKUP, events.append)
    [ready] = events
    assert isinstance(ready, Resolved) and Path(ready.stream).read_bytes() == b"audio"
    assert asked == [] and len(calls) == 1


def test_only_a_retry_waits_for_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = delayed(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    fresh = Recording(discover(ritmelli.features), {}, LOADING)
    run.resolve(DECK, fresh.post)
    save_on_wait(monkeypatch, calls)
    run.resolve(DECK, fresh.post)
    assert fresh.posted == [Resolved(DECK, STREAM)] * 2
    retry = LOADING.put(QueueState(retrying=DECK.ref, retries=1))
    again = Recording(discover(ritmelli.features), {}, retry)
    run.resolve(DECK, again.post)
    [resumed] = again.posted
    assert isinstance(resumed, Resolved) and Path(resumed.stream).is_file()
    assert len(asked) == 2 and len(calls) == 1


def test_a_canceled_plan_keeps_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    files = plant_download(monkeypatch, b"audio")
    ready = standby.audio(DECK, "abcdefghijk", lambda: None, None, retrying=False)
    assert ready is not None
    assert standby.audio(NEXT, "abcdefghijk", stopped, None, retrying=False) is None
    assert files[0].is_file()
    assert standby.audio(DECK, "abcdefghijk", lambda: None, None, retrying=True) is None
