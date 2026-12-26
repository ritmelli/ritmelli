from collections.abc import Callable
from concurrent.futures import Future, wait
from pathlib import Path
from typing import Any

import pytest

import ritmelli.features
from ritmelli.audio.effects import DeckFailed, LoadDeck
from ritmelli.audio.growing import Growing
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.queue.skip import Skip
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Event, State
from ritmelli.kernel.command import discover
from ritmelli.ports.ffmpeg.tuning import FREEZE_S
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_find_test import SENT
from ritmelli.sources.run_similar_test import LOADING
from ritmelli.sources.run_test import STREAM, plant_ask
from ritmelli.sources.skip_test import BACKUP, CHOSEN, delayed, finish, save_on_wait
from ritmelli.sources.standby_test import DECK, NEXT, REF, plant_download

REQUESTED = State().put(PlaybackState(Track(REF, "First", 213.0), "loading"))


def stopped() -> None:
    raise children.SourceFailed("stopped")


@pytest.mark.parametrize("requesting", (NEXT, DECK))
def test_a_stop_leaves_the_download_for_a_later_refusal(
    monkeypatch: pytest.MonkeyPatch, requesting: Resolve
) -> None:
    calls = delayed(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    assert standby.audio(requesting, "abcdefghijk", stopped, pytest.fail) is None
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
    assert standby.audio(DECK, "abcdefghijk", lambda: None) is not None
    assert standby.audio(NEXT, "abcdefghijk", stopped) is None
    assert files[0].is_file()
    assert standby.audio(DECK, "abcdefghijk", lambda: None, retrying=True) is None


def test_a_chosen_track_keeps_playing_from_one_download(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    dropped = REQUESTED.put(QueueState(retrying=REF, retries=1))
    whole = {"file": "abcdefghijk.webm", "hit": SENT | {"ref": REF}}
    streams: list[str] = []
    polls: list[float] = []
    now = [0.0]
    monkeypatch.setattr(children, "clock", lambda: now[0])

    def arriving(answer: int, said: object) -> Callable[..., Any]:
        def waited(futures: list[Future[Any]], timeout: float) -> Any:
            polls.append(timeout)
            if len(polls) % 2:
                now[0] += standby.BACKUP_WAIT - 0.1
                return wait(futures[:0], timeout=0)
            [call] = calls
            (Path(call[1]["folder"]) / "abcdefghijk.webm").write_bytes(b"audio")
            call[answer](said)
            return wait(futures, timeout=timeout)

        return waited

    for state, answer, said in (
        (REQUESTED, -2, 0.1),
        (dropped, -1, whole),
        (REQUESTED, -2, 1.0),
    ):
        keeper = Recording(discover(ritmelli.features), {}, state)
        monkeypatch.setattr(standby, "wait", arriving(answer, said))
        run.resolve(CHOSEN, keeper.post)
        [found] = keeper.posted
        assert isinstance(found, Resolved)
        streams.append(found.stream)
    assert list(map(type, streams)) == [Growing, str, str]
    assert len(set(streams)) == 1 and calls[0][2] is None and not asked
    assert polls == pytest.approx([standby.RECHECK, 0.1] * 3)
    assert standby.WAIT < standby.BACKUP_WAIT <= Skip.TIMEOUT - FREEZE_S
    broken = DeckFailed(LoadDeck(streams[0], 0.0, False, None), "broken")
    assert deck_failed(REQUESTED, broken).reply_on is None


def test_a_chosen_track_that_left_the_deck_gets_no_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    keeper = Recording(discover(ritmelli.features), {}, REQUESTED)
    empty = keeper.snapshot()._replace(state=State())

    def leave(futures: list[Future[Any]], timeout: float) -> Any:
        finish(calls[0])
        monkeypatch.setattr(keeper, "snapshot", lambda: empty)
        return wait(futures, timeout=timeout)

    monkeypatch.setattr(standby, "wait", leave)
    run.resolve(CHOSEN, keeper.post)
    assert keeper.posted == [ResolveFailed(CHOSEN, "403")] and len(calls) == 1
