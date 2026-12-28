from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Condition, Event
from typing import override

import pytest

from ritmelli.audio import growing
from ritmelli.audio.growing import Growing


def test_discard_and_readers_wait_for_each_other(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    waiting = Event()

    class Meeting(Condition):
        @override
        def __enter__(self) -> bool:
            waiting.set()
            return super().__enter__()

    changed = Meeting()
    monkeypatch.setattr(growing, "Condition", lambda: changed)
    file = tmp_path / "part.webm"
    file.write_bytes(b"part")
    stream = Growing(str(file))
    reader = stream.blocks(Event())
    assert next(reader) == b"part"
    with ThreadPoolExecutor(1) as pool:
        with changed:
            waiting.clear()
            discard = pool.submit(stream.discard, file.unlink)
            assert waiting.wait(1) and file.exists()
        discard.result()
        with changed:
            waiting.clear()
            close = pool.submit(reader.close)
            assert waiting.wait(1) and file.exists()
        close.result()
        assert not file.exists()
        file.write_bytes(b"more")
        fresh = Growing(str(file))
        with changed:
            waiting.clear()
            read = pool.submit(next, fresh.blocks(Event()))
            assert waiting.wait(1)
            fresh.discard(file.unlink)
            assert not file.exists()
        with pytest.raises(FileNotFoundError):
            read.result()
