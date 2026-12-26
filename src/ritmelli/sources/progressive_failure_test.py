from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from ritmelli.audio.growing import Growing
from ritmelli.sources import children, run, standby
from ritmelli.sources.run_find_test import SENT
from ritmelli.sources.run_test import STREAM, plant_ask
from ritmelli.sources.skip_test import BACKUP, delayed
from ritmelli.sources.standby_test import DECK, REF, prepared


@pytest.mark.parametrize("name", ("no match", "empty", "directory"))
def test_unusable_webm_waits(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    calls = delayed(monkeypatch)
    plant_ask(monkeypatch, {"stream": STREAM})
    run.resolve(DECK, lambda _: None)
    [call] = calls
    folder = Path(call[1]["folder"])
    file = folder / "abcdefghijk.webm"
    with monkeypatch.context() as local:
        if name == "directory":
            file.mkdir()
            directory = SimpleNamespace(st_mode=file.stat().st_mode, st_size=4096)
            local.setattr(Path, "stat", Mock(return_value=directory))
        elif name == "empty":
            file.touch()
        else:
            (folder / "another.webm").write_bytes(b"data")
            (folder / "abcdefghijk.m4a").write_bytes(b"data")
        call[-2](0.1)
    assert not standby.kept[REF].ready.done()
    call[-1](children.SourceFailed("failed"))
    assert prepared(BACKUP) is None


@pytest.mark.parametrize("end", ("interrupted", "wrong track", "wrong file"))
def test_failed_transfer_raises(monkeypatch: pytest.MonkeyPatch, end: str) -> None:
    calls = delayed(monkeypatch)
    plant_ask(monkeypatch, {"stream": STREAM})
    run.resolve(DECK, lambda _: None)
    [call] = calls
    (Path(call[1]["folder"]) / "abcdefghijk.webm").write_bytes(b"first")
    call[-2](0.1)
    hit = prepared(BACKUP)
    assert hit and isinstance(hit.stream, Growing)
    blocks = hit.stream.blocks(Event())
    assert next(blocks) == b"first"
    if end == "interrupted":
        call[-1](children.SourceFailed(end))
    else:
        name = "another.webm" if end == "wrong file" else "abcdefghijk.webm"
        ref = "youtube:bbbbbbbbbbb" if end == "wrong track" else REF
        call[-1]({"file": name, "hit": SENT | {"ref": ref}})
    with pytest.raises(OSError, match="download failed"):
        next(blocks)
    assert prepared(DECK) is None and len(calls) == 1
