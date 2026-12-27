from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import ritmelli.features
from ritmelli.audio.growing import Growing
from ritmelli.features.library.save import Save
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


def test_a_refused_song_downloads_once(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    calls = delayed(monkeypatch)
    dropped = REQUESTED.put(QueueState(retrying=REF, retries=1))
    streams: list[str] = []

    def arrive(*_: object, timeout: float) -> SimpleNamespace:
        assert timeout == pytest.approx(0.1)
        [call] = calls
        file = Path(call[1]["folder"]) / "abcdefghijk.webm"
        file.write_bytes(b"audio")
        if not streams:
            call[-2](0.1)
        else:
            call[-1]({"file": file.name, "hit": SENT | {"ref": REF}})
        monkeypatch.setattr(keeper, "snapshot", lambda: saving)
        return SimpleNamespace(done=True)

    monkeypatch.setattr(standby, "wait", arrive)
    times = iter([0, 0, standby.BACKUP_WAIT - 0.1] * 2)
    monkeypatch.setattr(children, "clock", times.__next__)
    for state in (REQUESTED, dropped):
        keeper = Recording(discover(ritmelli.features), {}, state)
        saving = keeper.snapshot()._replace(state=SAVING)
        run.resolve(CHOSEN, keeper.post)
        [found] = keeper.posted
        assert isinstance(found, Resolved)
        streams.append(found.stream)
    assert list(map(type, streams)) == [Growing, str] and streams[0] == streams[1]
    assert not asked and calls[0][2] == standby.DAY
    assert standby.WAIT < standby.BACKUP_WAIT < Skip.TIMEOUT - FREEZE_S


def test_a_replaced_request_stays_quiet(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    keeper = Recording(discover(ritmelli.features), {}, REQUESTED)
    now = keeper.snapshot()

    def release(*_: object, **__: object) -> SimpleNamespace:
        monkeypatch.setattr(keeper, "snapshot", lambda: later)
        return SimpleNamespace(done=list(map(finish, calls)))

    monkeypatch.setattr(standby, "wait", release)
    before = (("worker", BACK), ("lock", SAVING))
    for moment, state in (*before, ("wait", AGAIN), ("wait", BACK)):
        later = now._replace(state=state)
        calls = delayed(monkeypatch)
        monkeypatch.setattr(keeper, "snapshot", lambda: now)
        with patch.object(standby, "lock") as lock:
            if moment == "worker":
                release()
            elif moment == "lock":
                lock.__enter__.side_effect = release
            run.resolve(CHOSEN, keeper.post)
        assert len(calls) == (moment == "wait")
    assert keeper.posted == [ResolveFailed(CHOSEN, "403")] * 4
    assert capsys.readouterr().err.count("backup: NotRequested preparing") == 4
