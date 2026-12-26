from collections.abc import Callable
from concurrent.futures import Future, wait
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest

import ritmelli.features
from ritmelli.audio.growing import Growing
from ritmelli.features.library.save import Save
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.playback.stop import Stop
from ritmelli.features.queue.previous import Previous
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

SONG = Track(REF, "First", 213.0)
REQUESTED = State().put(PlaybackState(SONG, "loading", backup=(CHOSEN,)))
SAVING = Save(REF[8:]).apply(REQUESTED).state
BACK = Previous().apply(Stop().apply(REQUESTED).state).state
PLAYED = load(REQUESTED, SONG, 0.0, False)[0]
AGAIN = State().put(PlaybackState(SONG, "loading", backup=(replace(CHOSEN),)))


def stopped() -> None:
    raise children.SourceFailed("stopped")


@pytest.mark.parametrize("requesting", (NEXT, DECK))
def test_a_stop_leaves_the_download_for_a_later_refusal(
    monkeypatch: pytest.MonkeyPatch, requesting: Resolve
) -> None:
    calls = delayed(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    assert not standby.audio(requesting, REF[8:], stopped, pytest.fail, lambda: None)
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
    streams, polls, now = list[str](), list[float](), [0.0]
    monkeypatch.setattr(children, "clock", lambda: now[0])

    def arriving(answer: int, said: object) -> Callable[..., Any]:
        def waited(futures: list[Future[Any]], timeout: float) -> Any:
            polls.append(timeout)
            if len(polls) % 2:
                saving = keeper.snapshot()._replace(state=SAVING)
                monkeypatch.setattr(keeper, "snapshot", lambda: saving)
                now[0] += standby.BACKUP_WAIT - 0.1
                return wait(futures[:0], timeout=0)
            [call] = calls
            (Path(call[1]["folder"]) / "abcdefghijk.webm").write_bytes(b"audio")
            call[answer](said)
            return wait(futures, timeout=timeout)

        return waited

    for state, waited in (
        (REQUESTED, arriving(-2, 0.1)),
        (dropped, arriving(-1, whole)),
        (REQUESTED, wait),
    ):
        keeper = Recording(discover(ritmelli.features), {}, state)
        monkeypatch.setattr(standby, "wait", waited)
        run.resolve(CHOSEN, keeper.post)
        [found] = keeper.posted
        assert isinstance(found, Resolved)
        streams.append(found.stream)
    assert list(map(type, streams)) == [Growing, str, str]
    assert len(set(streams)) == 1 and calls[0][2] is None and not asked
    assert polls == pytest.approx([standby.RECHECK, 0.1] * 2)
    assert standby.WAIT < standby.BACKUP_WAIT < Skip.TIMEOUT - FREEZE_S


def leave(
    monkeypatch: pytest.MonkeyPatch, held: str, now: State
) -> tuple[int, list[Event]]:
    calls = delayed(monkeypatch)
    keeper = Recording(discover(ritmelli.features), {}, REQUESTED)
    later = keeper.snapshot()._replace(state=now)

    def released(*_: object, **__: object) -> SimpleNamespace:
        monkeypatch.setattr(keeper, "snapshot", lambda: later)
        return SimpleNamespace(done=list(map(finish, calls)))

    monkeypatch.setattr(standby, "wait", released)
    with patch.object(standby, "lock") as lock:
        lock.__enter__.side_effect = released if held == "lock" else None
        if held == "worker":
            released()
        run.resolve(CHOSEN, keeper.post)
    return len(calls), keeper.posted


def test_a_backup_the_deck_no_longer_waits_for_starts_and_plays_nothing(
    monkeypatch: pytest.MonkeyPatch,
    recorded: list[dict[str, Any]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    refused = [ResolveFailed(CHOSEN, "403")]
    for held, now in (("worker", BACK), ("lock", SAVING), ("lock", PLAYED)):
        assert leave(monkeypatch, held, now) == (0, refused)
    for now in (BACK, AGAIN):
        assert leave(monkeypatch, "file", now) == (1, refused)
    assert recorded == []
    assert capsys.readouterr().err.count("backup: NotRequested preparing") == 5
