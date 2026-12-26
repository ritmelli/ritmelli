import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.storage import disk

REFUSED = PermissionError(13, "Permission denied")
WAITS = int(disk.TRIES) - 1


class Outside:
    """Another program: it holds path, and acts at one of the waits of the save."""

    def __init__(self, path: Path, patch: pytest.MonkeyPatch, /) -> None:
        self.reads = self.swaps = False
        self.waits: list[float] = []
        self.now, self.fsync = 0.0, Mock()
        self.at: dict[int, Callable[[], object]] = {}
        self._path, self._read, self._replace = path, Path.read_bytes, os.replace

        def held(each: Path) -> bytes:
            if self.reads and each == path:
                raise REFUSED
            return self._read(each)

        patch.setattr(Path, "read_bytes", held)
        patch.setattr(os, "replace", self._swapped)
        patch.setattr(os, "fsync", self.fsync)
        patch.setattr(disk.time, "monotonic", lambda: self.now)
        patch.setattr(disk.time, "sleep", self._slept)

    def _swapped(self, source: Path, target: Path, /) -> None:
        if self.swaps and target == self._path:
            raise REFUSED
        self._replace(source, target)

    def _slept(self, seconds: float, /) -> None:
        self.waits.append(seconds)
        self.now += seconds
        self.at.get(len(self.waits), int)()

    def holds(self, on: bool, /) -> None:
        self.reads = self.swaps = on


def after(held: disk.Held, /) -> tuple[bytes, disk.Held]:
    return b"new after " + (held if isinstance(held, bytes) else b"none"), held


def test_a_held_file_is_waited_for_to_the_last_try_and_a_refused_read_alone_is_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "settings.json"
    path.write_bytes(b"old")
    outside = Outside(path, monkeypatch)
    outside.holds(True)
    outside.at[WAITS] = lambda: outside.holds(False)

    assert (disk.rewrite(path, after), path.read_bytes()) == (b"old", b"new after old")
    assert outside.waits == [disk.STEP] * WAITS
    path.unlink()
    assert (disk.rewrite(path, after), len(outside.waits)) == (None, WAITS)
    path.write_bytes(b"old")
    outside.reads = True
    assert disk.rewrite(path, after) == disk.Unreadable(str(REFUSED))
    outside.reads = False
    assert (path.read_bytes(), len(outside.waits)) == (b"new after none", WAITS)
    outside.now = 0.0
    outside.holds(True)
    with pytest.raises(PermissionError, match="Permission denied"):
        disk.rewrite(path, after)
    assert (len(outside.waits), outside.now) == (WAITS + 100, 1.0)

    def slow(_: int) -> None:
        outside.now += 0.6
        outside.holds(True)

    outside.holds(False)
    outside.now, outside.fsync.side_effect = 0.0, slow
    outside.at[len(outside.waits) + 5] = lambda: outside.holds(False)
    assert disk.rewrite(path, after) == b"new after none"
    assert (path.read_bytes(), outside.now) == (b"new after new after none", 0.65)
    assert [each.name for each in tmp_path.iterdir()] == ["settings.json"]


def test_a_folder_that_takes_no_new_file_fails_with_no_wait_and_keeps_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "settings.json"
    path.write_bytes(b"old")
    outside = Outside(path, monkeypatch)
    monkeypatch.setattr(tempfile, "mkstemp", Mock(side_effect=REFUSED))
    with pytest.raises(PermissionError):
        disk.rewrite(path, after)

    assert (outside.waits, path.read_bytes()) == ([], b"old")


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

    temporaries: list[int] = []

    def changed(_: int) -> None:
        temporaries.append(len([*tmp_path.glob("*.tmp")]))
        path.write_bytes(bytes(len(temporaries)))
        outside.now += 0.3

    outside.now, outside.fsync.side_effect = 0.0, changed
    with pytest.raises(
        PermissionError, match=r"^settings\.json changed as it was saved$"
    ):
        disk.rewrite(path, after)
    assert (temporaries, outside.now) == ([1] * 4, pytest.approx(1.23))
    assert [each.name for each in tmp_path.iterdir()] == ["settings.json"]


def test_a_temporary_file_that_another_program_holds_does_not_fail_the_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "settings.json"
    path.write_bytes(b"old")
    outside = Outside(path, monkeypatch)
    outside.swaps = True
    outside.at[1] = lambda: (path.write_bytes(b"theirs"), outside.holds(False))
    unlink = Mock(side_effect=[REFUSED, FileNotFoundError])
    monkeypatch.setattr(Path, "unlink", unlink)

    assert disk.rewrite(path, after) == b"theirs"
    assert (path.read_bytes(), unlink.call_count) == (b"new after theirs", 2)
