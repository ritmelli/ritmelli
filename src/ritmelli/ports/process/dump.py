"""The Python stack of a child that native code crashed, from what faulthandler writes
on the stderr of the child: every thread, each with its last call first. On Windows it
also writes for an exception that a library catches to go on, so the stack of an
exception counts only when the child ended with the code of that one."""

import re

from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.outside import FRAME, Json
from ritmelli.diagnostics.trace import MOST_FRAMES, placed

FATAL = "Fatal Python error"
EXCEPTION = "Windows fatal exception: "
NAMED = {
    0xC0000005: "access violation",
    0xC0000006: "page error",
    0xC000008E: "float divide by zero",
    0xC0000091: "float overflow",
    0xC0000094: "int divide by zero",
    0xC0000095: "integer overflow",
    0xC00000FD: "stack overflow",
}
CRASHED = "Current thread 0x"
ANOTHER = "Thread 0x"
CALL = re.compile(r"  File (.+), line ([\d?]+) in (.+)")
HIDDEN: dict[str, Json] = {
    "file": "other",
    "function": "other",
    "line": 0,
    "ours": False,
}


def _frame(file: str, line: str, function: str) -> dict[str, Json]:
    """A call in the shape that `diagnostics.passed` takes, since one frame out of it
    would refuse the whole stack."""
    try:
        place, ours = placed(file.strip('"'))
        return FRAME(
            {"file": place, "function": function, "line": int(line), "ours": ours}
        )
    except ValueError:
        return HIDDEN


class Dump:
    """It keeps nothing until a crash begins, and then only the thread that crashed,
    which can come after hundreds of lines of the others, and of it the calls nearest to
    the crash. Others write on the same stderr too, so a header can come after half a
    line, the name of an exception anywhere before the first header, and an empty line
    in the middle of a stack."""

    def __init__(self) -> None:
        self._head, self._thread = "", ANOTHER
        self._frames: list[dict[str, Json]] = []

    def read(self, line: str) -> None:
        if FATAL in line or EXCEPTION in line:
            self._head, self._thread, self._frames = line, "", []
        elif CRASHED in line or ANOTHER in line:
            self._thread = line
        elif not self._thread:
            self._head += line
        elif CRASHED in self._thread and len(self._frames) < MOST_FRAMES:
            if call := CALL.search(line):
                self._frames.append(_frame(*call.groups()))

    def fault(self, code: int) -> Record | None:
        """The fault of a child that ended with code, None with no stack of its
        crash."""
        name = NAMED.get(code, f"{code:08x}")
        crash = FATAL in self._head or name in self._head
        if not (crash and self._frames):
            return None
        stack = {"type": "NativeCrash", "frames": self._frames[::-1], "causes": []}
        fault = stack | {"numbers": {"exit": code}}
        return {"kind": "fault", "opens": True, "where": "native", "fault": fault}
