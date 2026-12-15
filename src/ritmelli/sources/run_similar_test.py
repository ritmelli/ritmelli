import pytest

import ritmelli.features
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State
from ritmelli.kernel.command import discover
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import ResolveFailed
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_find_test import plant_once
from ritmelli.sources.run_test import plant_ask
from ritmelli.sources.standby_test import NEXT, plant_download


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

    assert standby.audio(NEXT, "abcdefghijk", removed) is None
    assert len(calls) == 1
