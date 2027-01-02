"""A process that died in native code, with no error of Python. The module it died in
can belong to another program of the person, so here it is always `other`, and no number
goes with it that would tell which it was."""

from typing import LiteralString

from ritmelli.diagnostics.calls import tell


def crash(process: LiteralString, /, *, opens: bool, exception: int, pid: int) -> None:
    numbers = {"exception": exception, "pid": pid}
    record = {"kind": "crash", "opens": opens, "process": process, "numbers": numbers}
    tell(record | {"module": "other"})
