import threading
from pathlib import Path
from typing import override

from ritmelli.machine.aftermath.readers import lines


def test_a_long_file_waits_a_moment_every_200_lines_and_a_huge_line_comes_in_pieces(
    tmp_path: Path,
) -> None:
    file, got, waits = tmp_path / "x.log", list[bytes](), list[tuple[int, bool]]()

    class Paced(threading.Event):
        @override
        def wait(self, timeout: float | None = None) -> bool:
            waits.append((len(got), timeout is not None and 0 < timeout < 0.01))
            return False

    whole, huge = b"x" * ((64 << 10) - 1) + b"\n", b"x" * (64 << 10)
    file.write_bytes(b"\n" * 500 + whole + huge + b"\n")
    for line in lines(file, Paced()):
        got.append(line)
    assert waits == [(200, True), (400, True)]
    assert got[500:] == [whole, huge, b"\n"]
