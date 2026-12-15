from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import ritmelli.features
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Event, State
from ritmelli.kernel.command import discover
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_find_test import plant_once
from ritmelli.sources.run_test import STREAM, plant_ask, plant_source
from ritmelli.sources.standby_test import DECK, NEXT, REF, empty_cache, plant_download

HEAD = Entry("q1", REF, "First", similar=True)
QUEUE = State().put(QueueState(items=(HEAD,)))
FINDING = QUEUE.put(TransitionState(stage="finding", qid="q1"))


def test_only_the_requested_track_starts_work(monkeypatch: pytest.MonkeyPatch) -> None:
    files = plant_download(monkeypatch, b"audio")
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    other = replace(HEAD, ref="youtube:bbbbbbbbbbb")
    changed = FINDING.put(QueueState(items=(other,)))
    for state in (changed, QUEUE, FINDING.put(QueueState())):
        keeper = Recording(discover(ritmelli.features), {}, state)
        run.resolve(NEXT, keeper.post)
        assert keeper.posted == [ResolveFailed(NEXT, "no longer requested")]
    assert files == asked == []
    keeper = Recording(discover(ritmelli.features), {}, FINDING)
    run.resolve(NEXT, keeper.post)
    assert isinstance(keeper.posted[0], Resolved) and len(files) == 1 and not asked


OTHER = replace(NEXT, ref="planted:abcdefghijk")


@pytest.mark.parametrize(
    "effect", (DECK, replace(NEXT, similar=False), replace(NEXT, attempt=2), OTHER)
)
def test_stream_only(monkeypatch: pytest.MonkeyPatch, effect: Resolve) -> None:
    plant_source(monkeypatch)
    files = plant_download(monkeypatch, b"audio")
    plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    run.resolve(effect, events.append)
    assert files == [] and events == [Resolved(effect, STREAM)]


def test_fallback_after_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    empty_cache(monkeypatch)
    calls = plant_once(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    keeper = Recording(discover(ritmelli.features), {}, FINDING)
    before = keeper.snapshot()
    after = before._replace(state=QUEUE)
    with patch.object(keeper, "snapshot", side_effect=[before, after, after]):
        run.resolve(NEXT, keeper.post)
    assert keeper.posted == [ResolveFailed(NEXT, "no longer requested")] and not asked
    last = standby.RECHECK / 2
    end = standby.PREPARE
    times = iter([0, 0, end - last, end, 32, 32])
    monkeypatch.setattr(children, "clock", lambda: next(times))
    pause = SimpleNamespace(done=False)
    with patch.object(standby, "wait", return_value=pause) as poll:
        run.resolve(NEXT, lambda e: keeper.post(e))
    first, short = (c.kwargs["timeout"] for c in poll.call_args_list)
    assert first < 1 and short == last
    assert calls[0][2] < 30.1
    assert keeper.posted[-1] == Resolved(NEXT, STREAM)
    assert asked[0][2] == run.RESOLVE_TIMEOUT
