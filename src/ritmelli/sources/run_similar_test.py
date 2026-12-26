from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import ritmelli.features
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_deck_failed_test import RUNNING
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Event, State
from ritmelli.kernel.command import discover
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_find_test import SENT, plant_once
from ritmelli.sources.run_test import STREAM, plant_ask, plant_source
from ritmelli.sources.skip_test import CHOSEN
from ritmelli.sources.standby_test import DECK, NEXT, REF, empty_cache, plant_download

HEAD = Entry("q1", REF, "First", similar=True)
QUEUE = State().put(QueueState(items=(HEAD,)))
FINDING = QUEUE.put(TransitionState(stage="finding", qid="q1"))
LOADING = State().put(PlaybackState(Track(REF, "First", similar=True), "loading"))
SAVING = LOADING.put(LibraryState(downloads=(replace(RUNNING, id=REF),)))


def test_only_the_requested_track_starts_work(monkeypatch: pytest.MonkeyPatch) -> None:
    files = plant_download(monkeypatch, b"audio")
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    other = replace(HEAD, ref="youtube:bbbbbbbbbbb")
    changed = FINDING.put(QueueState(items=(other,)))
    for request, state in (
        (NEXT, changed),
        (NEXT, QUEUE),
        (NEXT, FINDING.put(QueueState())),
        (DECK, State()),
        (replace(DECK, ref=other.ref), LOADING),
        (replace(DECK, attempt=2), State()),
        (CHOSEN, SAVING),
    ):
        keeper = Recording(discover(ritmelli.features), {}, state)
        run.resolve(request, keeper.post)
        why = request.stream_error or "no longer requested"
        assert keeper.posted == [ResolveFailed(request, why)]
    assert files == asked == []
    same_next = FINDING.put(replace(QUEUE[QueueState], retrying=REF, retries=1))
    for request, state in ((NEXT, same_next), (DECK, SAVING)):
        keeper = Recording(discover(ritmelli.features), {}, state)
        run.resolve(request, keeper.post)
        assert isinstance(keeper.posted[0], Resolved)
    assert len(files) == 1 and not asked
    retry = LOADING.put(QueueState(retrying=REF, retries=1))
    keeper = Recording(discover(ritmelli.features), {}, retry)
    run.resolve(DECK, keeper.post)
    assert keeper.posted == [Resolved(DECK, STREAM)] and len(files) == 1
    empty_cache(monkeypatch)
    run.resolve(DECK, keeper.post)
    assert len(files) == 1 and len(asked) == 2


def test_both_failures_give_one_reply(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    files = plant_download(monkeypatch, None)
    asked = plant_ask(monkeypatch, children.SourceFailed("403"))
    events: list[Event] = []
    run.resolve(DECK, events.append)
    report = capsys.readouterr().err
    assert report.startswith("autoplay: SourceFailed preparing abcdefghijk")
    assert events == [ResolveFailed(DECK, "403")]
    assert len(files) == len(asked) == 1


OTHER = replace(DECK, ref="planted:abcdefghijk")
RETRY = replace(DECK, attempt=2, until=0.5)


@pytest.mark.parametrize("requesting", (Resolve(REF), RETRY, OTHER))
def test_stream_only(monkeypatch: pytest.MonkeyPatch, requesting: Resolve) -> None:
    plant_source(monkeypatch)
    files = plant_download(monkeypatch, b"audio")
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    track = Track(requesting.ref, "One", similar=True)
    deck = State().put(PlaybackState(track)) if requesting.similar else State()
    keeper = Recording(discover(ritmelli.features), {}, deck)
    run.resolve(requesting, keeper.post)
    assert files == [] and keeper.posted == [Resolved(requesting, STREAM)]
    assert asked[0][-1] == (1 if requesting == RETRY else run.RESOLVE_TIMEOUT)


def test_fallback_after_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    empty_cache(monkeypatch)
    calls = plant_once(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    keeper = Recording(discover(ritmelli.features), {}, FINDING)
    before = keeper.snapshot()
    after = before._replace(state=QUEUE)
    snapshots = [before, before, after, after]
    with patch.object(keeper, "snapshot", side_effect=snapshots):
        with patch.object(standby, "wait", side_effect=[SimpleNamespace(done=False)]):
            run.resolve(NEXT, keeper.post)
    assert keeper.posted == [ResolveFailed(NEXT, "no longer requested")] and not asked
    last = standby.RECHECK / 2
    end = standby.PREPARE
    times = iter([0, 0, 0, end - last, end, 32, 32, 32, 32, 32, 40, 40, 40])
    monkeypatch.setattr(children, "clock", lambda: next(times))
    pause = SimpleNamespace(done=False)
    with patch.object(standby, "wait", return_value=pause) as poll:
        run.resolve(NEXT, lambda e: keeper.post(e))
    first, short = (c.kwargs["timeout"] for c in poll.call_args_list)
    assert first < 1 and short == last
    assert calls[0][2] == end < 30.1
    assert keeper.posted[-1] == Resolved(NEXT, STREAM)
    assert asked[0][2] == run.RESOLVE_TIMEOUT
    file = Path(calls[0][1]["folder"]) / "late.webm"
    file.write_bytes(b"audio")
    calls[0][-1]({"file": file.name, "hit": SENT | {"ref": REF}})
    retry = LOADING.put(QueueState(retrying=REF, retries=1))
    resuming = Recording(discover(ritmelli.features), {}, retry)
    run.resolve(DECK, resuming.post)
    [ready] = resuming.posted
    assert isinstance(ready, Resolved) and ready.stream == str(file)
    assert len(asked) == 1 and len(calls) == 1
    events: list[Event] = []
    second = replace(DECK, ref="youtube:bbbbbbbbbbb")
    with patch.object(standby, "wait") as waiting:
        run.resolve(second, events.append)
    waiting.assert_not_called()
    assert events == [Resolved(second, STREAM)]
    assert calls[1][2] == standby.WAIT
    assert 3.5 < asked[1][2] == run.RESOLVE_TIMEOUT - standby.WAIT
