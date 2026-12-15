from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import ritmelli.features
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Event, State
from ritmelli.kernel.command import discover
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_find_test import plant_once
from ritmelli.sources.run_test import STREAM, plant_ask, plant_source
from ritmelli.sources.standby_test import DECK, NEXT, REF, plant_download

HEAD = Entry("q1", REF, "First", similar=True)
QUEUE = State().put(QueueState(items=(HEAD,)))
FINDING = QUEUE.put(TransitionState(stage="finding", qid="q1"))
PLAYING = State().put(PlaybackState(Track(REF, "First", similar=True), "loading"))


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
        (replace(DECK, ref=other.ref), PLAYING),
        (replace(DECK, attempt=2), State()),
    ):
        keeper = Recording(discover(ritmelli.features), {}, state)
        run.resolve(request, keeper.post)
        assert keeper.posted == [ResolveFailed(request, "no longer requested")]
    assert files == asked == []
    for request, state in ((NEXT, FINDING), (DECK, PLAYING)):
        keeper = Recording(discover(ritmelli.features), {}, state)
        run.resolve(request, keeper.post)
        assert isinstance(keeper.posted[0], Resolved)
    assert len(files) == 1 and not asked


def test_a_removed_track_frees_the_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    plant_download(monkeypatch, None)
    calls = plant_once(monkeypatch)

    def removed() -> None:
        if poll.called:
            raise children.SourceFailed("removed")

    for letter in "abcd":
        target = letter * 11
        effect = replace(NEXT, ref=f"youtube:{target}")
        pause = SimpleNamespace(done=False)
        with patch.object(standby, "wait", side_effect=[pause]) as poll:
            assert standby.audio(effect, target, removed) is None
            poll.assert_called_once()
    folder = Path(calls[0][1]["folder"])
    assert folder.is_dir()
    calls[0][-1](children.SourceFailed("gone"))
    assert not folder.exists()

    def evict() -> None:
        old = standby.kept.pop(REF)
        old.answer.set_result(children.SourceFailed("gone"))
        old.folder.cleanup()

    assert standby.audio(NEXT, REF[8:], evict) is None


OTHER = replace(DECK, ref="planted:abcdefghijk")


@pytest.mark.parametrize("requesting", (Resolve(REF), replace(DECK, attempt=2), OTHER))
def test_stream_only(monkeypatch: pytest.MonkeyPatch, requesting: Resolve) -> None:
    plant_source(monkeypatch)
    files = plant_download(monkeypatch, b"audio")
    plant_ask(monkeypatch, {"stream": STREAM})
    track = Track(requesting.ref, "One", similar=True)
    deck = State().put(PlaybackState(track)) if requesting.similar else State()
    keeper = Recording(discover(ritmelli.features), {}, deck)
    run.resolve(requesting, keeper.post)
    assert files == [] and keeper.posted == [Resolved(requesting, STREAM)]


def test_stream_deadlines(monkeypatch: pytest.MonkeyPatch) -> None:
    plant_download(monkeypatch, None)
    calls = plant_once(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    times = iter([0, 0, 0, 20, 20, 49, 50, 50, 50])
    monkeypatch.setattr(children, "clock", lambda: next(times))
    events: list[Event] = []
    second = replace(NEXT, ref="youtube:bbbbbbbbbbb")
    pauses = [SimpleNamespace(done=False)] * 2
    with patch.object(standby, "wait", side_effect=pauses) as wait:
        run.resolve(DECK, events.append)
        run.resolve(second, events.append)
    assert events == [Resolved(DECK, STREAM), Resolved(second, STREAM)]
    budget = run.RESOLVE_TIMEOUT
    assert [call[2] for call in calls] == [standby.WAIT, standby.PREPARE]
    assert [call[2] for call in asked] == [budget - standby.WAIT, budget]
    assert wait.call_count == 2
    assert all(c.kwargs["timeout"] < run.RESOLVE_PAUSE for c in wait.call_args_list)
