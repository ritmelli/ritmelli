import io
import os
import re
import threading
from pathlib import Path
from typing import Any, override

import pytest

from ritmelli.transports import run_log
from ritmelli.transports.run_log import MOST_BYTES, SLACK_BYTES, Capped, Dated

STAMP = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d"


def undated(path: Path, /) -> list[str]:
    text = path.read_bytes().decode()
    assert re.fullmatch(rf"({STAMP} .*{os.linesep})*", text)
    return re.findall(rf"^{STAMP} (.*){os.linesep}", text, re.MULTILINE)


def quarters(letters: bytes, /) -> list[bytes]:
    return [bytes([letter]) * SLACK_BYTES for letter in letters]


def test_each_line_has_its_time_and_two_threads_never_share_one(tmp_path: Path) -> None:
    dated = Dated(tmp_path / "run.err")
    assert dated.write("one ") == 4
    other = threading.Thread(target=print, args=("two\nthree",), kwargs={"file": dated})
    other.start()
    other.join()
    print("line", "\ud800", file=dated)
    dated.close()
    assert undated(tmp_path / "run.err") == ["two", "three", "one line \\ud800"]


def test_a_full_file_goes_aside_each_time_it_fills(tmp_path: Path) -> None:
    file = Capped(tmp_path / "run.err")
    for quarter in quarters(b"abcdefghi"):
        file.append(quarter)
    file.close()
    assert (tmp_path / "run.previous.err").read_bytes() == b"".join(quarters(b"efgh"))
    assert [(tmp_path / "run.err").read_bytes()] == quarters(b"i")


def test_a_file_that_cannot_go_aside_takes_a_quarter_more_and_tries_again_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 0.0
    monkeypatch.setattr(run_log, "monotonic", lambda: now)
    path, aside = tmp_path / "run.err", tmp_path / "run.previous.err"
    aside.mkdir()
    file = Capped(path)
    for quarter in quarters(b"abcdef"):
        file.append(quarter)
    aside.rmdir()
    now = 59.9
    file.append(b"lost")
    assert (path.read_bytes(), aside.exists()) == (b"".join(quarters(b"abcde")), False)
    now = 60.0
    file.append(b"kept")
    assert (path.read_bytes(), aside.stat().st_size) == (b"kept", 5 * SLACK_BYTES)
    file.close()


def test_a_line_the_disk_refuses_or_cuts_is_lost_whole_and_the_next_one_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused = iter([False, True])
    room = iter([9, 9, 9])

    class Filling(io.FileIO):
        @override
        def write(self, line: Any, /) -> int:
            return super().write(line[: next(room, None)])

    def opened(path: Path, mode: str, **_options: Any) -> io.FileIO:
        if next(refused, False):
            raise PermissionError(13, "another program holds the file")
        return Filling(path, mode)

    monkeypatch.setattr(Path, "open", opened)
    dated = Dated(tmp_path / "run.err")
    for letter in "xyabc":
        print(letter * (MOST_BYTES // 2), file=dated)
    dated.close()
    kept = undated(tmp_path / "run.previous.err") + undated(tmp_path / "run.err")
    assert [line[0] for line in kept] == ["a", "c"]


def test_a_stuck_disk_holds_no_print_and_holds_the_close_only_for_a_while(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_open: Any = Path.open
    real_join = threading.Thread.join
    disk, waited = threading.Event(), list[float | None]()

    def opened(path: Path, *given: Any, **options: Any) -> Any:
        disk.wait()
        return real_open(path, *given, **options)

    def join(_thread: threading.Thread, timeout: float | None = None) -> None:
        waited.append(timeout)

    monkeypatch.setattr(Path, "open", opened)
    monkeypatch.setattr(threading.Thread, "join", join)
    before = set(threading.enumerate())
    dated = Dated(tmp_path / "run.err")
    [writer] = set(threading.enumerate()) - before
    print("one", file=dated)
    print("two", file=dated)
    dated.close()
    monkeypatch.setattr(run_log, "datetime", None)
    disk.set()
    real_join(writer)
    assert undated(tmp_path / "run.err") == ["one", "two"]
    assert (writer.name, writer.daemon, waited) == ("run-log", True, [1.0])
