import os
from collections.abc import Callable
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.storage import disk

REFUSED = PermissionError(13, "Permission denied")
WAITS = int(disk.TRIES) - 1


class Outside:
    """Another program: it holds path, always or until a time, and acts at one of the
    waits of the save. Each read of path takes the time of slow."""

    def __init__(self, path: Path, patch: pytest.MonkeyPatch, /) -> None:
        self.reads = self.swaps = False
        self.waits: list[float] = []
        self.now = self.until = self.slow = 0.0
        self.fsync = Mock()
        self.at: dict[int, Callable[[], object]] = {}
        self._path, self._read, self._replace = path, Path.read_bytes, os.replace

        def contents(each: Path) -> bytes:
            return self._contents(each)

        patch.setattr(Path, "read_bytes", contents)
        patch.setattr(os, "replace", self._swapped)
        patch.setattr(os, "fsync", self.fsync)
        patch.setattr(disk.time, "sleep", self._slept)
        patch.setattr(disk.time, "monotonic", lambda: self.now)

    def _contents(self, each: Path, /) -> bytes:
        if each == self._path:
            self.now += self.slow
            if self.reads and each.exists():
                raise REFUSED
        return self._read(each)

    def _swapped(self, source: Path, target: Path, /) -> None:
        held = self.swaps or self.now < self.until
        if held and self._path in (source, target):
            raise REFUSED
        self._replace(source, target)

    def _slept(self, seconds: float, /) -> None:
        self.waits.append(seconds)
        self.now += seconds
        self.at.get(len(self.waits), int)()

    def holds(self, on: bool, /) -> None:
        self.reads = self.swaps = on


def test_each_try_of_the_swap_looks_first_and_a_refused_look_is_a_try_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "settings.json"
    path.write_bytes(b"old")
    outside, looks = Outside(path, monkeypatch), list[disk.Held]()

    def look() -> None:
        looks.append(disk.contents(path))

    outside.swaps = True
    outside.at[2] = lambda: (path.write_bytes(b"theirs"), outside.holds(False))
    disk.write_bytes(path, b"new", look)
    assert (path.read_bytes(), looks) == (b"new", [b"old", b"old", b"theirs"])
    outside.swaps = True
    with pytest.raises(PermissionError):
        disk.write_bytes(path, b"newer", look)
    assert (len(looks), len(outside.waits)) == (4 + WAITS, 2 + WAITS)

    outside.swaps = False
    refused = Mock(side_effect=[REFUSED] * WAITS + [None])
    disk.write_bytes(path, b"last", refused)
    assert (path.read_bytes(), len(outside.waits)) == (b"last", 2 + 2 * WAITS)
    with pytest.raises(OSError, match="No space left"):
        disk.write_bytes(path, b"no", Mock(side_effect=OSError(28, "No space left")))
    assert (path.read_bytes(), len(outside.waits)) == (b"last", 2 + 2 * WAITS)
    assert [each.name for each in tmp_path.iterdir()] == ["settings.json"]


def test_a_refused_file_is_unreadable_with_no_second_try(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused = Mock(side_effect=REFUSED)
    monkeypatch.setattr(Path, "read_bytes", refused)
    assert disk.read(tmp_path) == disk.Unreadable("[Errno 13] Permission denied")
    refused.assert_called_once_with()
