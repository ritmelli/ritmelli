from pathlib import Path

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
from ritmelli.sources.run_test import STREAM, plant_ask
from ritmelli.sources.skip_test import BACKUP, delayed, save_on_wait
from ritmelli.sources.standby_test import DECK, NEXT, plant_download


def test_a_replaced_recommendation_starts_no_download_or_stream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = plant_download(monkeypatch, b"audio")
    asked = plant_ask(monkeypatch)
    head = Entry("q2", "youtube:bbbbbbbbbbb", "Another", similar=True)
    state = State().put(QueueState(items=(head,)))
    finding = state.put(TransitionState(stage="finding", qid=head.qid))
    keeper = Recording(discover(ritmelli.features), {}, finding)
    run.resolve(NEXT, keeper.post)
    assert files == asked == []
    assert keeper.posted == [ResolveFailed(NEXT, "no longer requested")]


def test_a_removed_track_releases_the_worker_before_its_child_answers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plant_download(monkeypatch, None)
    calls = plant_once(monkeypatch)

    def removed() -> None:
        raise children.SourceFailed("removed")

    for letter in "abcd":
        target = letter * 11
        effect = Resolve(f"youtube:{target}", similar=True, lane="transition.next")
        assert standby.audio(effect, target, removed) is None
    folder = Path(calls[0][1]["folder"])
    assert folder.is_dir()
    calls[0][-1](children.SourceFailed("gone"))
    assert not folder.exists()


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
    assert asked == []
    assert len(calls) == 1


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
