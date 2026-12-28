from dataclasses import replace
from pathlib import Path
from threading import Event
from unittest.mock import patch

import pytest

from ritmelli.audio.growing import Growing
from ritmelli.sources import children, standby
from ritmelli.sources.prepare_test import NOW
from ritmelli.sources.run_find_test import SENT
from ritmelli.sources.skip_test import delayed
from ritmelli.sources.standby_test import DECK, prepared


def test_stops_and_timeouts_bound_downloads(monkeypatch: pytest.MonkeyPatch) -> None:
    for error in (children.NotRequested("stop"), TimeoutError()):
        calls = delayed(monkeypatch)
        first = replace(DECK, ref=NOW.ref)
        with patch.object(standby, "wait", side_effect=error):
            assert not prepared(first)
        [(_, request, _, progress, done)] = calls
        file = Path(request["folder"]) / "aaaaaaaaaaa.webm"
        file.write_bytes(b"part")
        progress(0.1)
        playing = prepared(first)
        assert playing and isinstance(playing.stream, Growing)
        reader = playing.stream.blocks(Event())
        assert next(reader) == b"part"
        with patch.object(standby, "wait", side_effect=error):
            for letter in "bcdefghijkl":
                assert not prepared(replace(DECK, ref="youtube:" + letter * 11))
        assert len(calls) == standby.KEEP + 1
        shared = prepared(first)
        assert shared and isinstance(shared.stream, Growing)
        joined = shared.stream.blocks(Event())
        assert next(joined) == b"part" and len(calls) == standby.KEEP + 1
        with file.open("ab") as output:
            output.write(b"end")
        done({"file": file.name, "hit": SENT | {"ref": NOW.ref}})
        assert list(reader) == list(joined) == [b"end"]
        with patch.object(standby, "wait", side_effect=error):
            assert not prepared(DECK) and len(calls) == standby.KEEP + 2
        cached = prepared(first)
        assert cached and cached.stream == str(file) and len(calls) == standby.KEEP + 2


def test_a_request_at_completion_skips_a_broken_evicted_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    with patch.object(standby, "wait", side_effect=TimeoutError()):
        assert not prepared(DECK)
    [(_, request, _, progress, done)] = calls
    file = Path(request["folder"]) / "abcdefghijk.webm"
    file.write_bytes(b"part")
    progress(0.1)
    playing = prepared(DECK)
    assert playing and isinstance(playing.stream, Growing)
    playing.stream.failed = True
    standby.kept[DECK.ref].answer.add_done_callback(lambda _: prepared(DECK))
    with patch.object(standby, "wait", side_effect=TimeoutError()):
        for letter in "bcd":
            assert not prepared(replace(DECK, ref="youtube:" + letter * 11))
        done({"file": file.name, "hit": SENT | {"ref": DECK.ref}})
    assert len(calls) == standby.KEEP + 2 and not file.exists()
