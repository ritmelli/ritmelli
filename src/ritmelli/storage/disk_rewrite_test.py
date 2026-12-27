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
            if self.reads and each == path and path.exists():
                raise REFUSED
            return self._read(each)

        patch.setattr(Path, "read_bytes", held)
        patch.setattr(os, "replace", self._swapped)
        patch.setattr(os, "fsync", self.fsync)
        patch.setattr(disk.time, "monotonic", lambda: self.now)
        patch.setattr(disk.time, "sleep", self._slept)

    def _swapped(self, source: Path, target: Path, /) -> None:
        if self.swaps and self._path in (source, target):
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


def nothing(_: disk.Held, /) -> None: ...


def test_a_held_file_is_waited_for_to_the_last_try_and_a_refused_read_alone_is_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "settings.json"
    path.write_bytes(b"old")
    outside = Outside(path, monkeypatch)
    outside.holds(True)
    outside.at[WAITS] = lambda: outside.holds(False)

    assert disk.rewrite(path, after, nothing) == b"old"
    assert path.read_bytes() == b"new after old"
    assert outside.waits == [disk.STEP] * WAITS
    path.unlink()
    assert (disk.rewrite(path, after, nothing), len(outside.waits)) == (None, WAITS)
    path.write_bytes(b"old")
    outside.reads = True
    assert disk.rewrite(path, after, nothing) == disk.Unreadable(str(REFUSED))
    outside.reads = False
    assert (path.read_bytes(), len(outside.waits)) == (b"new after none", WAITS)
    outside.now = 0.0
    outside.holds(True)
    with pytest.raises(PermissionError, match="Permission denied"):
        disk.rewrite(path, after, nothing)
    assert outside.waits == [disk.STEP] * 2 * WAITS

    def slow(_: int) -> None:
        outside.now += 0.6
        outside.holds(True)

    outside.holds(False)
    outside.now, outside.fsync.side_effect = 0.0, slow
    outside.at[len(outside.waits) + 5] = lambda: outside.holds(False)
    assert disk.rewrite(path, after, nothing) == b"new after none"
    assert path.read_bytes() == b"new after new after none"
    assert outside.now == pytest.approx(0.6 + 5 * disk.STEP)

    def gone(_: object) -> None:
        outside.now += 0.2
        path.unlink()

    for written, kept in ((gone, nothing), (None, gone)):
        outside.now, outside.fsync.side_effect = 0.0, written
        disk.rewrite(path, after, kept)
        assert (path.exists(), outside.now) == (True, 0.2)
    assert [each.name for each in tmp_path.iterdir()] == ["settings.json"]


def test_a_folder_that_takes_no_new_file_fails_with_no_wait_and_keeps_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "settings.json"
    path.write_bytes(b"old")
    outside = Outside(path, monkeypatch)
    monkeypatch.setattr(tempfile, "mkstemp", Mock(side_effect=REFUSED))
    with pytest.raises(PermissionError):
        disk.rewrite(path, after, nothing)

    assert (outside.waits, path.read_bytes()) == ([], b"old")


def test_a_file_another_program_changes_meanwhile_is_read_again_before_it_goes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "settings.json"
    path.write_bytes(b"old")
    outside, seen = Outside(path, monkeypatch), list[disk.Held]()
    outside.swaps = True
    outside.at[2] = lambda: (path.write_bytes(b"theirs"), outside.holds(False))

    def kept(held: disk.Held, /) -> None:
        seen.append(held)
        if len(seen) == 3:
            path.write_bytes(b"last")

    assert disk.rewrite(path, after, kept) == b"last"
    assert path.read_bytes() == b"new after last"
    assert seen == [b"old", b"old", b"theirs", b"last"]

    temporaries: list[int] = []

    def changed(_: int) -> None:
        temporaries.append(len([*tmp_path.glob("*.tmp")]))
        path.write_bytes(bytes(len(temporaries)))
        outside.now += 0.25

    def replaced(_: disk.Held, /) -> None:
        path.write_bytes(bytes(9 + len(outside.waits)))

    outside.now, outside.fsync.side_effect = 0.0, changed
    assert disk.rewrite(path, after, seen.append) == bytes(3)
    assert (path.read_bytes(), seen[4:]) == (b"new after " + bytes(3), [bytes(4)])
    assert (temporaries, outside.now) == ([1] * 4, 1.0)
    outside.fsync.side_effect = None
    gone = Mock(side_effect=FileNotFoundError)
    for keep, waits in ((gone, WAITS), (replaced, 2 * WAITS)):
        outside.now = 0.0
        with pytest.raises(
            PermissionError,
            match=r"^settings\.json changed or was held as it was saved$",
        ):
            disk.rewrite(path, after, keep)
        assert outside.now == pytest.approx(waits * disk.STEP)
    assert [each.name for each in tmp_path.iterdir()] == ["settings.json"]


def test_a_file_held_only_while_the_new_one_is_written_is_kept_as_it_was_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "settings.json"
    path.write_bytes(b"old")
    outside, seen = Outside(path, monkeypatch), list[disk.Held]()

    def made(held: disk.Held, /) -> tuple[bytes, disk.Held]:
        outside.holds(held == b"old")
        return after(held)

    outside.at[1] = lambda: outside.holds(False)
    assert disk.rewrite(path, made, seen.append) == b"old"
    refused = disk.Unreadable(str(REFUSED))
    assert (path.read_bytes(), seen) == (b"new after old", [refused, b"old"])

    def same(held: disk.Held, /) -> tuple[bytes, disk.Held]:
        path.write_bytes(b"theirs")
        return b"same", held

    assert disk.rewrite(path, same, seen.append) == b"theirs"
    assert (path.read_bytes(), outside.fsync.call_count) == (b"same", 2)


def test_a_temporary_file_that_another_program_holds_does_not_fail_the_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "settings.json"
    path.write_bytes(b"old")
    outside = Outside(path, monkeypatch)
    outside.swaps = True
    outside.at[1] = lambda: (path.write_bytes(b"theirs"), outside.holds(False))
    unlink, refusals = Path.unlink, [REFUSED]

    def refused(each: Path) -> None:
        if refusals:
            raise refusals.pop()
        unlink(each)

    monkeypatch.setattr(Path, "unlink", refused)
    assert disk.rewrite(path, after, nothing) == b"theirs"
    assert path.read_bytes() == b"new after theirs"
    assert [each.name for each in tmp_path.iterdir()] == ["settings.json"]


def test_a_file_is_kept_by_a_link_and_with_no_links_by_a_copy_or_by_moving_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path, beside = tmp_path / "settings.json", tmp_path / "beside-1.json"
    path.write_bytes(b"old")
    outside, unread = Outside(path, monkeypatch), disk.Unreadable("refused")
    outside.swaps = True
    with pytest.raises(PermissionError):
        disk.keep(path, unread, beside)
    assert not beside.exists()
    outside.swaps = False
    disk.keep(path, unread, beside)
    assert (beside.samefile(path), path.read_bytes()) == (True, b"old")
    monkeypatch.setattr(os, "link", Mock(side_effect=OSError(95, "Not supported")))
    copied, moved = tmp_path / "beside-2.json", tmp_path / "beside-3.json"
    disk.keep(path, b"old", copied)
    assert (copied.samefile(path), copied.read_bytes()) == (False, b"old")
    disk.keep(path, unread, moved)
    assert (path.exists(), moved.read_bytes()) == (False, b"old")
    path = copied
    outside = Outside(moved, monkeypatch)
    outside.swaps = True
    with pytest.raises(PermissionError):
        disk.keep(path, b"old", moved)

    assert outside.waits == []
