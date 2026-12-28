from dataclasses import replace
from pathlib import Path
from threading import Event as Stop
from unittest.mock import patch

import pytest

import ritmelli.features
from ritmelli.audio.growing import Growing
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Event
from ritmelli.kernel.command import discover
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import PrepareAudio, Resolve, Resolved
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_find_test import SENT
from ritmelli.sources.run_similar_test import LOADING
from ritmelli.sources.run_test import STREAM, plant_ask
from ritmelli.sources.skip_test import BACKUP, delayed, save_on_wait
from ritmelli.sources.standby_test import DECK, NEXT, REF, plant_download, prepared


def stopped() -> None:
    raise children.NotRequested("stopped")


@pytest.mark.parametrize("requesting", (NEXT, DECK))
def test_a_stop_leaves_the_download_for_a_later_refusal(
    monkeypatch: pytest.MonkeyPatch, requesting: Resolve
) -> None:
    calls = delayed(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []

    def wanted() -> None:
        if calls:
            stopped()

    assert standby.audio(requesting, "abcdefghijk", wanted, pytest.fail) is None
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


def test_readers_rejoin_at_capacity_and_outlive_eviction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    standby.prepare(PrepareAudio(REF, ""), lambda: True)
    [(_, request, _, progress, done)] = calls
    file = Path(request["folder"]) / "abcdefghijk.webm"
    file.write_bytes(b"part")
    progress(0.1)
    playing = prepared(DECK)
    assert playing and isinstance(playing.stream, Growing)
    reader = playing.stream.blocks(Stop())
    assert next(reader) == b"part"

    def prepare(letters: str) -> None:
        for letter in letters:
            standby.prepare(PrepareAudio("youtube:" + letter * 11, ""), lambda: True)

    prepare("bc")
    canceled = replace(DECK, ref="youtube:aaaaaaaaaaa")
    with patch.object(standby, "lock") as guard:

        def wanted() -> None:
            if guard.__enter__.called:
                stopped()

        assert standby.audio(canceled, canceled.ref[8:], wanted) is None
    prepare("defghijkl")
    assert len(calls) == standby.TRANSFERS and calls[-1][1]["target"] == "ddddddddddd"
    shared = prepared(DECK)
    assert shared and isinstance(shared.stream, Growing)
    joined = shared.stream.blocks(Stop())
    assert next(joined) == b"part" and len(calls) == standby.TRANSFERS
    prepare("bcd")
    with file.open("ab") as output:
        output.write(b"end")
    done({"file": file.name, "hit": SENT | {"ref": REF}})
    assert file.exists() and list(reader) == [b"end"]
    assert file.exists() and list(joined) == [b"end"]
    assert not file.exists()
    prepare("e")
    assert len(calls) == standby.TRANSFERS + 1


def test_a_request_at_completion_skips_a_broken_evicted_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    monkeypatch.setattr(standby, "WAIT", 0)
    assert not prepared(DECK)
    [(_, request, _, progress, done)] = calls
    file = Path(request["folder"]) / "abcdefghijk.webm"
    file.write_bytes(b"part")
    progress(0.1)
    playing = prepared(DECK)
    assert playing and isinstance(playing.stream, Growing)
    playing.stream.failed = True
    standby.kept[REF].answer.add_done_callback(lambda _: prepared(DECK))
    for letter in "bcd":
        assert not prepared(replace(DECK, ref="youtube:" + letter * 11))
    done({"file": file.name, "hit": SENT | {"ref": REF}})
    assert len(calls) == standby.TRANSFERS + 1 and not file.exists()
