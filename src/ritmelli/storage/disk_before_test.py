import os
from collections.abc import Callable
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.storage import disk

REFUSED = PermissionError(13, "Permission denied")
WAITS = int(disk.TRIES) - 1


class Disk:
    def __init__(self, path: Path, patch: pytest.MonkeyPatch, /) -> None:
        self.path, read, replace = path, Path.read_bytes, os.replace
        self.reads = self.swaps = False
        self.now = self.until = self.slow = 0.0
        self.fsync, self.waits = Mock(), 0
        self.at: dict[int, Callable[[], object]] = {}

        def contents(each: Path) -> bytes:
            if each == path:
                self.now += self.slow
                if self.reads:
                    raise REFUSED
            return read(each)

        def swap(source: Path, target: Path) -> None:
            if target == path and (self.swaps or self.now < self.until):
                raise REFUSED
            replace(source, target)

        def sleep(seconds: float) -> None:
            self.now += seconds
            self.waits += 1
            self.at.get(self.waits, int)()

        patch.setattr(Path, "read_bytes", contents)
        patch.setattr(os, "replace", swap)
        patch.setattr(os, "fsync", self.fsync)
        patch.setattr(disk.time, "sleep", sleep)
        patch.setattr(disk.time, "monotonic", lambda: self.now)

    def write(self, data: bytes, refused: bool, delay: float, _: int) -> None:
        self.now += delay
        self.reads = refused
        self.path.write_bytes(data)

    def holds(self, on: bool, *_: object) -> None:
        self.reads = self.swaps = on


def test_each_try_looks_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    io = Disk(tmp_path / "settings.json", monkeypatch)
    io.until = float(disk.STEP)
    look = Mock(side_effect=[None, *[REFUSED] * (WAITS - 1), None])
    disk.write_bytes(io.path, b"last", look)
    assert (look.call_count, io.waits) == (WAITS + 1, WAITS)
    with pytest.raises(OSError, match="No space left"):
        disk.write_bytes(io.path, b"no", Mock(side_effect=OSError(28, "No space left")))
    assert (io.path.read_bytes(), io.waits) == (b"last", WAITS)
    assert list(tmp_path.iterdir()) == [io.path]


def test_no_retry_on_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    refused = Mock(side_effect=REFUSED)
    monkeypatch.setattr(Path, "read_bytes", refused)
    assert disk.read(tmp_path) == disk.Unreadable(str(REFUSED))
    refused.assert_called_once_with()
