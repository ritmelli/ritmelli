import contextlib
import math
import threading
from pathlib import Path
from typing import override

import pytest

from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath.readers import Stopped, follow, lines


class Log:
    """A log that another program writes, and what is told of it from one bookmark to
    the next."""

    def __init__(self, folder: Path) -> None:
        self.file, self.copy = folder / "x.log", folder / "x.log.1"
        self.bookmark: Json = None

    def write(self, text: str) -> None:
        with self.file.open("ab") as file:
            file.write(text.encode())

    def told(self) -> str:
        told, never = list[bytes](), threading.Event()
        kept = follow(self.file, self.copy, self.bookmark, never, told.append)
        self.bookmark = kept
        return b"".join(told).decode()


def test_a_long_file_waits_a_moment_after_each_slice_and_a_huge_line_comes_in_pieces(
    tmp_path: Path,
) -> None:
    file, got, waits = tmp_path / "x.log", list[bytes](), list[tuple[int, bool]]()

    class Paced(threading.Event):
        @override
        def wait(self, timeout: float | None = None) -> bool:
            waits.append((len(got), timeout is not None and 0 < timeout < 0.01))
            return False

    huge = b"x" * (64 << 10)
    file.write_bytes(b"\n" * 500 + huge + b"\n")
    for line in lines(file, Paced()):
        got.append(line)
    assert waits == [(200, True), (400, True)]
    assert got[500:] == [huge, b"\n"]


def test_a_log_that_started_again_loses_no_line_and_repeats_none(
    tmp_path: Path,
) -> None:
    log = Log(tmp_path)
    assert log.told() == ""
    log.write("born\n")
    assert (log.told(), log.told()) == ("born\n", "")
    log.write("a\nhal")
    assert (log.told(), log.told()) == ("a\n", "")
    log.write("f\nb\n")
    assert log.told() == "half\nb\n"
    log.write("c\ncut")
    log.file.replace(log.copy)
    log.write("longer than the place in the one before\n")
    assert log.told() == "c\nlonger than the place in the one before\n"
    log.write("d\n")
    log.file.replace(log.copy)
    assert (log.told(), log.told()) == ("d\n", "")
    log.write("e\n")
    assert log.told() == "e\n"


def test_a_log_that_started_again_twice_is_told_whole(tmp_path: Path) -> None:
    """The file of the bookmark stays in another folder, so that no new one takes its
    identity: Windows never gives it again, and Linux does at once."""
    log = Log(tmp_path)
    log.write("a\n")
    assert log.told() == ""
    log.file.replace(tmp_path / "gone")
    log.write("b\n")
    log.file.replace(log.copy)
    log.write("c\n")
    assert (log.told(), log.told()) == ("b\nc\n", "")


def test_no_bookmark_or_a_damaged_one_tells_only_what_comes_after(
    tmp_path: Path,
) -> None:
    log = Log(tmp_path)
    log.write("a\n")
    log.file.replace(log.copy)
    assert log.told() == ""
    log.write("b\n")
    assert log.told() == "b\n"
    inode = log.file.stat().st_ino
    numbers: list[Json] = [-1, 0.0, math.nan, "0"]
    shapes: list[Json] = [None, "x", [inode], [inode, 0, 0], ["x", 0]]
    for each in (*shapes, *([inode, number] for number in numbers)):
        log.bookmark = each
        assert log.told() == "", each
        log.write("c\n")
        assert (log.told(), log.told()) == ("c\n", ""), each
    log.bookmark = [inode, 10**30]
    assert log.told().startswith("b\nc\n")
    assert log.told() == ""


def test_a_log_that_starts_again_in_the_middle_of_a_read_loses_and_repeats_nothing(
    tmp_path: Path,
) -> None:
    """Windows refuses to rename a log that is open here, so it goes on in the same."""
    log, told = Log(tmp_path), list[bytes]()
    log.bookmark = []
    log.write("a\n")
    log.file.replace(log.copy)
    log.write("b\n")

    def tell(line: bytes) -> None:
        told.append(line)
        if line == b"a\n":
            with contextlib.suppress(PermissionError):
                log.file.replace(log.copy)
            log.write("c\n")

    never = threading.Event()
    log.bookmark = follow(log.file, log.copy, log.bookmark, never, tell)
    assert b"".join(told).decode() + log.told() == "a\nb\nc\n"
    assert log.told() == ""


def test_an_app_that_closes_during_the_read_of_a_short_log_keeps_no_bookmark(
    tmp_path: Path,
) -> None:
    log, closes = Log(tmp_path), threading.Event()
    log.write("a\n")
    with pytest.raises(Stopped):
        follow(log.file, log.copy, [], closes, lambda _: closes.set())
