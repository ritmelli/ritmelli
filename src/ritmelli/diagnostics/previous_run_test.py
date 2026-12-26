import json
import os
from io import FileIO
from pathlib import Path
from typing import Any, override

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics import calls, journal
from ritmelli.diagnostics.journal_test import lines


class Disk(FileIO):
    """Full, it still takes what fits in the last block of the file: here, a byte."""

    full = False

    @override
    def write(self, line: Any, /) -> int:
        return super().write(line[:1] if self.full else line)


def test_the_next_run_reads_how_the_one_before_it_ended_and_its_last_records(
    tmp_path: Path,
) -> None:
    file = tmp_path / journal.FILE
    with journal.journal(tmp_path, {"version": "1.2.0"}):
        assert diagnostics.previous() is None
        for n in range(7):
            diagnostics.health("a.wrong", opens=True, n=n)
        diagnostics.reason("a.shelf", opens=True)
        for _ in range(300):
            calls.tell({"kind": "step", "opens": False, "pad": "x" * 300})
    [start, *told] = file.read_bytes().splitlines(keepends=True)
    fits = [n for n in range(len(told)) if len(b"".join(told[n:])) <= 64 << 10]
    os.utime(file, (0, 500.5))
    with journal.journal(tmp_path, {}):
        before = diagnostics.previous()
    last = tuple(map(json.loads, told[fits[0] :]))
    opened = tuple(map(json.loads, told[2:7]))
    begun = json.loads(start)
    assert before == diagnostics.Previous(begun, 500.5, "closed", last, opened)
    for killed, left in ((b"".join([start, *told[:2]]), 2), (start, 0)):
        file.write_bytes(killed)
        with journal.journal(tmp_path, {}):
            before = diagnostics.previous()
        assert before and (before.cause, len(before.last)) == (None, left)


def test_a_damaged_line_hides_no_other_and_a_run_goes_on_from_the_copy(
    tmp_path: Path,
) -> None:
    file, aside = (tmp_path / f"{journal.FILE}{end}" for end in ("", ".previous"))
    file.mkdir()
    assert journal.previous_of(file) is None
    file.rmdir()
    with journal.journal(tmp_path, {}):
        for n in range(3):
            diagnostics.health("a.wrong", opens=True, n=n)
    [start, *told] = file.read_bytes().splitlines(keepends=True)
    damaged = [b"\0" * 9, b'{"opens": true, "\xff', b"5", b"[" * 20_000]
    file.write_bytes(b"".join([start, *told[:3], *(b"%b\n" % d for d in damaged)]))
    whole = journal.previous_of(file)
    assert whole and [len(whole.last), len(whole.opened)] == [3, 3]
    file.write_bytes(start + told[2])
    aside.write_bytes(told[2] + start + told[0] + told[1])
    turned = journal.previous_of(file)
    assert turned and turned[2:] == whole[2:]
    aside.write_bytes(told[0])
    alone = journal.previous_of(file)
    assert alone and [*alone.last, *alone.opened] == [json.loads(told[2])] * 2
    file.write_bytes(start + told[0] + start[:-9] + b"\n" + told[1])
    assert journal.previous_of(file) is None


@pytest.mark.parametrize(("cut", "cause"), [(0, "closed"), (9, None)])
def test_a_run_that_left_no_line_hides_the_older_one_and_keeps_its_lines(
    cut: int, cause: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(journal, "FileIO", Disk)
    file = tmp_path / journal.FILE
    before = list[str | None]()
    with journal.journal(tmp_path, {}):
        pass
    file.write_bytes(file.read_bytes()[: -cut or None])
    for full in (True, False):
        monkeypatch.setattr(Disk, "full", full)
        with journal.journal(tmp_path, {}):
            told = diagnostics.previous()
            before.append(told.cause if told else "nobody")
    assert before == [cause, "nobody"]
    kinds = [each["kind"] for each in lines(file)]
    assert kinds == ["start", *["end"] * (not cut), "start", "end"]
