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
from ritmelli.sources.skip_test import BACKUP, save_on_wait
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


def test_a_refusal_can_join_a_new_preparation_without_opening_another_stream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plant_download(monkeypatch, None)
    calls = plant_once(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []

    def removed() -> None:
        raise children.SourceFailed("transition superseded")

    assert standby.audio(NEXT, "abcdefghijk", removed) is None
    save_on_wait(monkeypatch, calls)
    run.resolve(BACKUP, events.append)
    [ready] = events
    assert isinstance(ready, Resolved) and Path(ready.stream).read_bytes() == b"audio"
    assert asked == []
    assert len(calls) == 1


def test_an_early_end_waits_for_the_download_started_by_the_skip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plant_download(monkeypatch, None)
    calls = plant_once(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    run.resolve(DECK, events.append)

    save_on_wait(monkeypatch, calls)
    run.resolve(DECK, events.append)
    started, resumed = events
    assert started == Resolved(DECK, STREAM)
    assert isinstance(resumed, Resolved) and Path(resumed.stream).is_file()
    assert len(asked) == len(calls) == 1


def test_a_stop_during_download_launch_cancels_the_stream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plant_download(monkeypatch, None)
    calls = plant_once(monkeypatch)
    streams: list[str] = []

    def stopped() -> None:
        raise children.SourceFailed("stopped")

    def open_stream() -> Resolved:
        streams.append(STREAM)
        return Resolved(DECK, STREAM)

    assert standby.audio(DECK, "abcdefghijk", stopped, open_stream) is None
    assert len(calls) == 1 and streams == []
