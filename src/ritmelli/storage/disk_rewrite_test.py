import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.storage import disk

REFUSED = PermissionError(13, "Permission denied")


class Outside:
    """Another program: it holds path, and acts at one of the waits of the save."""

    def __init__(self, path: Path, patch: pytest.MonkeyPatch, /) -> None:
        self.reads = self.swaps = False
        self.waits: list[float] = []
        self.at: dict[int, Callable[[], object]] = {}
        self._path, self._read, self._replace = path, Path.read_bytes, os.replace

        def held(each: Path) -> bytes:
            if self.reads and each == path:
                raise REFUSED
            return self._read(each)

        patch.setattr(Path, "read_bytes", held)
        patch.setattr(os, "replace", self._swapped)
        patch.setattr(disk.time, "sleep", self._slept)

    def _swapped(self, source: Path, target: Path, /) -> None:
        if self.swaps and target == self._path:
            raise REFUSED
        self._replace(source, target)

    def _slept(self, seconds: float, /) -> None:
        self.waits.append(seconds)
        self.at.get(len(self.waits), int)()

    def holds(self, on: bool, /) -> None:
        self.reads = self.swaps = on


def after(held: disk.Held, /) -> tuple[bytes, disk.Held]:
    return b"new after " + (held if isinstance(held, bytes) else b"none"), held


def test_a_file_held_for_99_tries_is_read_and_swapped_on_the_100th_and_so_is_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "settings.json"
    path.write_bytes(b"old")
    outside = Outside(path, monkeypatch)
    outside.holds(True)
    outside.at[99] = lambda: outside.holds(False)

    assert (disk.rewrite(path, after), path.read_bytes()) == (b"old", b"new after old")
    assert outside.waits == [0.01] * 99
    path.unlink()
    assert (disk.rewrite(path, after), path.read_bytes()) == (None, b"new after none")
    assert len(outside.waits) == 99
    assert [each.name for each in tmp_path.iterdir()] == ["settings.json"]


def test_a_file_held_the_whole_time_stays_and_a_folder_that_takes_none_fails_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "settings.json"
    path.write_bytes(b"old")
    outside = Outside(path, monkeypatch)
    outside.swaps = True
    with pytest.raises(PermissionError):
        disk.rewrite(path, after)
    assert len(outside.waits) == 99
    outside.swaps = False
    monkeypatch.setattr(tempfile, "mkstemp", Mock(side_effect=REFUSED))
    with pytest.raises(PermissionError):
        disk.rewrite(path, after)

    assert (len(outside.waits), path.read_bytes()) == (99, b"old")
    assert [each.name for each in tmp_path.iterdir()] == ["settings.json"]


def test_a_file_another_program_changes_meanwhile_is_read_again_before_it_goes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "settings.json"
    path.write_bytes(b"old")
    outside, seen = Outside(path, monkeypatch), list[disk.Held]()
    outside.swaps = True
    outside.at[2] = lambda: (path.write_bytes(b"theirs"), outside.holds(False))

    def made(held: disk.Held, /) -> tuple[bytes, disk.Held]:
        seen.append(held)
        if held == b"theirs":
            path.write_bytes(b"last")
        return after(held)

    assert (disk.rewrite(path, made), path.read_bytes()) == (b"last", b"new after last")
    assert (seen, len(outside.waits)) == ([b"old", b"theirs", b"last"], 3)

    def chased(held: disk.Held, /) -> tuple[bytes, None]:
        path.write_bytes(f"after {held!r}"[:200].encode() + bytes(len(outside.waits)))
        return b"new", None

    with pytest.raises(
        PermissionError, match=r"^settings\.json changed as it was saved$"
    ):
        disk.rewrite(path, chased)
    assert len(outside.waits) == 102
    assert [each.name for each in tmp_path.iterdir()] == ["settings.json"]
