from concurrent.futures import Future, wait
from dataclasses import replace
from pathlib import Path
from threading import Event
from typing import Any
from unittest.mock import Mock, patch

import pytest

from ritmelli.audio.effects import DeckFailed, LoadDeck
from ritmelli.audio.growing import Growing
from ritmelli.features.playback.state import Anchor, PlaybackState
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.queue.on_deck_stream_test import DENIED
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.state import QueueState
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed
from ritmelli.sources.prepare_test import EARLY
from ritmelli.sources.run_find_test import SENT
from ritmelli.sources.run_similar_test import HEAD, LOADING
from ritmelli.sources.run_test import STREAM, plant_ask
from ritmelli.sources.skip_test import BACKUP, CHOSEN, delayed, save_on_wait
from ritmelli.sources.standby_test import DECK, NEXT, REF, prepared


@pytest.mark.parametrize("start", (0.0, 63.0))
def test_403_reuses_the_download(monkeypatch: pytest.MonkeyPatch, start: float) -> None:
    calls = delayed(monkeypatch)

    def lookup(*_args: Any) -> dict[str, str]:
        [call] = calls
        (Path(call[1]["folder"]) / "abcdefghijk.webm").write_bytes(b"start")
        call[-2](0.5)
        return {"stream": STREAM}

    asked = Mock(side_effect=lookup)
    monkeypatch.setattr(children, "ask", asked)
    deck = replace(LOADING[PlaybackState], anchor=Anchor(0, start), load_sent=True)
    state = LOADING.put(deck).put(QueueState(items=(HEAD,)))
    events: list[object] = []
    run.resolve(DECK, events.append)
    assert events.pop() == Resolved(DECK, STREAM)
    [call] = calls
    assert call[1]["temporary"]
    load = LoadDeck(STREAM, start, False, None, lane="deck.load")
    retry = deck_failed(state, DeckFailed(load, DENIED.reason))
    assert isinstance(retry.reply_on, Resolve)
    run.resolve(retry.reply_on, events.append)
    [hit] = events
    assert isinstance(hit, Resolved) and hit.id == call[1]["target"]
    resumed = resolved(retry.state, hit)
    assert resumed.state[QueueState] == state[QueueState]
    assert isinstance(resumed.reply_on, LoadDeck) and resumed.reply_on.start == start
    stream = resumed.reply_on.stream
    assert isinstance(stream, Growing)
    file = Path(stream)
    run.resolve(BACKUP, events.append)
    assert events.pop() == ResolveFailed(BACKUP, "403")
    blocks = stream.blocks(Event())
    assert next(blocks) == b"start"
    with file.open("ab") as writer:
        writer.write(b"end")
    with patch.object(stream, "notify", wraps=stream.notify) as notify:
        call[-2](0.9)
        notify.assert_called_once_with()
    assert next(blocks) == b"end"
    call[-1]({"file": file.name, "hit": SENT | {"ref": REF}})
    assert not list(blocks)
    assert standby.audio(DECK, REF[8:], lambda: None, retrying=True) is None
    assert len(calls) == asked.call_count == 1


@pytest.mark.parametrize("requesting", (DECK, NEXT, "retry"))
def test_only_a_fresh_skip_takes_the_growing_file(
    monkeypatch: pytest.MonkeyPatch, requesting: Resolve | str
) -> None:
    calls = delayed(monkeypatch)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    standby.prepare(EARLY, lambda: True)
    [call] = calls
    file = Path(call[1]["folder"]) / "abcdefghijk.webm"
    file.write_bytes(b"part")
    call[-2](0.3)
    if requesting == DECK:
        events: list[object] = []
        run.resolve(DECK, events.append)
        [hit] = events
        assert isinstance(hit, Resolved) and isinstance(hit.stream, Growing)
        assert hit.stream == str(file)
        assert not asked and prepared(BACKUP) is None
        load = LoadDeck(hit.stream, 30.0, False, None, lane="deck.load")
        retry = deck_failed(LOADING, DeckFailed(load, "403"))
        assert isinstance(retry.reply_on, Resolve)
        run.resolve(retry.reply_on, events.append)
        assert events.pop() == Resolved(BACKUP, STREAM)
        run.resolve(BACKUP, events.append)
        assert events.pop() == ResolveFailed(BACKUP, "403")
        call[-1]({"file": file.name, "hit": SENT | {"ref": REF}})
        ready = prepared(NEXT)
        assert ready and type(ready.stream) is str
        assert Path(ready.stream).read_bytes() == b"part"
    else:

        def complete(futures: list[Future[Any]], timeout: float) -> Any:
            assert not futures[0].done()
            file.write_bytes(b"audio")
            call[-1]({"file": file.name, "hit": SENT | {"ref": REF}})
            return wait(futures, timeout=timeout)

        monkeypatch.setattr(standby, "wait", complete)
        retrying = requesting == "retry"
        result = standby.audio(
            DECK if retrying else NEXT, REF[8:], lambda: None, retrying=retrying
        )
        assert result and type(result.stream) is str
        assert Path(result.stream).read_bytes() == b"audio"
    assert len(asked) == (1 if requesting == DECK else 0) and len(calls) == 1


def test_a_link_waits_for_the_file_name(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = delayed(monkeypatch)
    plant_ask(monkeypatch, {"stream": STREAM})
    link = "youtube:https://youtu.be/abcdefghijk"
    run.resolve(replace(DECK, ref=link), lambda _: None)
    [call] = calls
    assert not call[1]["temporary"]
    (Path(call[1]["folder"]) / "abcdefghijk.webm").write_bytes(b"part")
    call[-2](0.3)
    assert not standby.kept[link].ready.done()
    call[-1](children.SourceFailed("interrupted"))
    calls.clear()
    save_on_wait(monkeypatch, calls)
    events: list[object] = []
    run.resolve(replace(CHOSEN, ref=link), events.append)
    [found] = events
    assert isinstance(found, Resolved) and found.id == "abcdefghijk"
    assert Path(found.stream).read_bytes() == b"audio"
    assert len(calls) == 1 and not Path(call[1]["folder"]).exists()
