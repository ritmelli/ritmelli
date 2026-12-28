from dataclasses import replace
from pathlib import Path
from threading import Event as Stop
from unittest.mock import patch

import pytest

import ritmelli.features
from ritmelli.audio.growing import Growing, Temporary
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Event
from ritmelli.kernel.command import discover
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import PrepareAudio, Resolve, Resolved
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_find_test import SENT, plant_once
from ritmelli.sources.run_similar_test import LOADING
from ritmelli.sources.run_test import STREAM, plant_ask
from ritmelli.sources.skip_test import BACKUP, delayed, growing_file, save_on_wait
from ritmelli.sources.standby_test import DECK, NEXT, REF, plant_download, prepared


def stopped(canceled: bool = True) -> None:
    if canceled:
        raise children.NotRequested("stopped")


@pytest.mark.parametrize("requesting", (NEXT, DECK))
def test_a_stop_leaves_the_download_for_a_later_refusal(
    monkeypatch: pytest.MonkeyPatch, requesting: Resolve
) -> None:
    calls = delayed(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []

    hit = standby.audio(requesting, REF[8:], lambda: stopped(bool(calls)), pytest.fail)
    assert hit is None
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


def targets() -> list[str]:
    return [f"{i:011}" for i in range(int(standby.TRANSFERS))]


def test_a_canceled_plan_keeps_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    files = plant_download(monkeypatch, b"audio")
    ready = prepared(DECK)
    assert ready and isinstance(ready.stream, Temporary)
    assert standby.audio(NEXT, "abcdefghijk", stopped) is None
    assert files[0].is_file()
    assert standby.audio(DECK, "abcdefghijk", lambda: None, retrying=True) is None

    calls = plant_once(monkeypatch)
    *others, last = targets()
    for target in others:
        standby.prepare(PrepareAudio("youtube:" + target, REF), lambda: True)
    ready.stream.failed = True

    assert standby.audio(DECK, REF[8:], lambda: stopped(not files[0].exists())) is None
    standby.prepare(PrepareAudio("youtube:" + last, ""), lambda: True)
    assert not files[0].exists() and calls[-1][1]["target"] == last


def test_readers_rejoin_at_capacity_and_outlive_eviction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    standby.prepare(PrepareAudio(REF, ""), lambda: True)
    [call] = calls
    stream = growing_file(call)
    file = Path(stream)
    reader = stream.blocks(Stop())
    assert next(reader) == b"part"
    with patch.object(standby, "lock") as gate:
        fallback = standby.audio(
            BACKUP, REF[8:], lambda: stopped(gate.__exit__.called), pytest.fail
        )
        assert fallback is None and standby.kept[REF].can_stream

    def prepare(songs: list[str]) -> None:
        for target in songs:
            standby.prepare(PrepareAudio("youtube:" + target, ""), lambda: True)

    *others, last, extra = targets()
    prepare(others)
    canceled = replace(DECK, ref="youtube:aaaaaaaaaaa")
    with patch.object(standby, "lock") as guard:
        result = standby.audio(
            canceled, canceled.ref[8:], lambda: stopped(guard.__enter__.called)
        )
        assert result is None
    prepare([last, extra])
    assert len(calls) == standby.TRANSFERS and calls[-1][1]["target"] == last
    shared = prepared(DECK)
    assert shared and isinstance(shared.stream, Growing)
    joined = shared.stream.blocks(Stop())
    assert next(joined) == b"part" and len(calls) == standby.TRANSFERS
    prepare([*others, last])
    with file.open("ab") as output:
        output.write(b"end")
    call[-1]({"file": file.name, "hit": SENT | {"ref": REF}})
    assert file.exists() and list(reader) == [b"end"]
    assert file.exists() and list(joined) == [b"end"]
    assert not file.exists()
    prepare([extra])
    assert len(calls) == standby.TRANSFERS + 1 and calls[-1][1]["target"] == extra


def test_a_request_at_completion_skips_a_broken_evicted_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    monkeypatch.setattr(standby, "WAIT", 0)
    assert not prepared(DECK)
    [call] = calls
    stream = growing_file(call)
    file = Path(stream)
    stream.failed = True
    standby.kept[REF].answer.add_done_callback(lambda _: prepared(DECK))
    for target in targets()[:-1]:
        assert not prepared(replace(DECK, ref="youtube:" + target))
    before = len(calls)
    call[-1]({"file": file.name, "hit": SENT | {"ref": REF}})
    assert len(calls) == before + 1 and calls[-1][1]["target"] == REF[8:]
    assert not file.exists()
