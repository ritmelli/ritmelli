from queue import SimpleQueue
from typing import Any

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics import calls
from ritmelli.diagnostics.calls_test import Told
from ritmelli.ports.process.child import Child
from ritmelli.ports.process.child_exit_test import CRASHED, lived
from ritmelli.ports.process.dump import Dump
from ritmelli.reports.allowlist_test import SECRETS

CRASHES = """
import faulthandler
def reads():
    faulthandler._read_null()
def answers():
    reads()
faulthandler.enable()
answers()
"""
HOLDS = """
import subprocess, sys
held = [sys.executable, "-c", "import sys; sys.stdin.read()"]
subprocess.Popen(held, stdout=subprocess.DEVNULL)
"""
SAYS_AND_EXITS = "import sys; sys.stderr.write(sys.argv[2]); sys.exit(int(sys.argv[3]))"
CURRENT = "Current thread 0x00001a2b (most recent call first):"
WAITS = [
    "Thread 0x00002f1c (most recent call first):",
    '  File "threading.py", line 359 in wait',
    "",
]
OTHER = {"file": "other", "function": "other", "line": 0, "ours": False}


def call(file: str, function: str, line: int) -> str:
    return f'  File "{file}", line {line} in {function}'


def framed(file: str, function: str, line: int, ours: bool = False) -> dict[str, Any]:
    return {"file": file, "function": function, "line": line, "ours": ours}


def frames(lines: list[str], code: int) -> list[dict[str, Any]] | None:
    """The frames of the fault of a child that wrote lines and ended with code, None
    with no fault."""
    dump = Dump()
    for line in lines:
        dump.read(line)
    fault = dump.fault(code)
    return None if fault is None else fault["fault"]["frames"]


@pytest.mark.timeout(10)
def test_a_child_that_native_code_crashes_opens_the_report_by_its_python_stack(
    recorded: Told,
) -> None:
    child = lived([CRASHES, "--analyze"], lambda _: None)
    ended, fault = recorded
    del ended["at"], ended["up"], ended["numbers"]["seconds"], fault["at"], fault["up"]
    assert ended == {
        "kind": "child",
        "process": "analysis",
        "opens": False,
        "numbers": {"exit": CRASHED, "pid": child.pid},
    }
    stack = [("<module>", 8), ("answers", 6), ("reads", 4)]
    assert fault == {
        "kind": "fault",
        "process": "analysis",
        "opens": True,
        "where": "native",
        "fault": {
            "type": "NativeCrash",
            "frames": [framed("<string>", name, line) for name, line in stack],
            "causes": [],
            "numbers": {"exit": CRASHED},
        },
    }


@pytest.mark.timeout(10)
@pytest.mark.usefixtures("recorded")
def test_a_stderr_that_another_process_holds_delays_no_one_who_waits() -> None:
    told = SimpleQueue[calls.Record]()
    calls.record_with(told.put)
    first = list[bool]()

    def held(child: Child) -> None:
        ended, fault = told.get(timeout=5), told.get(timeout=5)
        assert (ended["opens"], fault["opens"]) == (False, True)
        told_at = calls.BEGAN + ended["up"] - child.born
        assert told_at - ended["numbers"]["seconds"] > 0.9
        child.close()

    lived([HOLDS + CRASHES, "--source"], held, lambda _: first.append(told.empty()))
    assert first == [True]


@pytest.mark.timeout(10)
def test_the_stack_counts_for_an_abort_and_never_for_a_child_that_exits_with_0(
    recorded: Told,
) -> None:
    aborted = ["Fatal Python error: Aborted", "", CURRENT, call("app.py", "main", 9)]
    said = "\n".join(aborted)
    lived([SAYS_AND_EXITS, "--source", said, "0"], lambda _: None)
    assert recorded == []
    lived([SAYS_AND_EXITS, "--source", said, "3"], lambda _: None)
    assert [(told["kind"], told["opens"]) for told in recorded] == [
        ("child", False),
        ("fault", True),
    ]


def test_the_frames_are_of_the_thread_that_crashed_and_have_no_folder_of_the_pc(
    recorded: Told,
) -> None:
    lines = [
        "half a line, then Windows fatal exception: access violation",
        "",
        *WAITS,
        CURRENT,
        "  Garbage-collecting",
        call(r"C:\Users\fulano\Lib\site-packages\numpy\_core\_methods.py", "_sum", 52),
        *(call(rf"C:\{each}\play.py", "play", 3) for each in SECRETS),
        call(r"ritmelli\ports\analysis\child.py", "Nome Secreto", 7),
        "  File ???, line ??? in ???",
        call(r"ritmelli\ports\analysis\child.py", "loudness", 96),
        call("app.py", "<module>", 240),
        "",
        *WAITS,
    ]
    dump = Dump()
    for line in lines:
        dump.read(line)
    assert diagnostics.passed("analysis", dump.fault(0xC0000005))
    [told] = recorded
    assert told["fault"]["frames"] == [
        framed("app.py", "<module>", 240, ours=True),
        framed("ports/analysis/child.py", "loudness", 96, ours=True),
        OTHER,
        OTHER,
        *[framed("other", "play", 3)] * len(SECRETS),
        framed("numpy/_core/_methods.py", "_sum", 52),
    ]


def test_an_exception_counts_only_when_the_child_ended_with_its_code() -> None:
    divides = "Windows fatal exception: int divide by zero"
    caught = [divides, "", CURRENT, call("a.py", "caught", 1), ""]
    heap = ["Windows fatal exception: code 0xc0000374", "", CURRENT]
    ends = [*heap, call("b.py", "ends", 2)]
    assert frames(caught, 0xC0000094) == [framed("a.py", "caught", 1)]
    assert frames(caught, 0xC0000409) is None
    assert frames([*caught, *ends], 0xC0000374) == [framed("b.py", "ends", 2)]
    assert frames([*caught, *ends], 0xC0000094) is None
    unknown_to_python = [*caught, heap[0], "", *WAITS]
    assert frames(unknown_to_python, 0xC0000374) is None
    assert frames([*heap, "  <no Python frame>"], 0xC0000374) is None
    assert frames(caught[2:], 0xC0000094) is None


def test_a_deep_stack_keeps_the_calls_nearest_to_the_crash() -> None:
    deep = [call("a.py", "again", line) for line in range(100)]
    lines = ["Windows fatal exception: stack overflow", "", CURRENT, *deep, "  ..."]
    kept = [framed("a.py", "again", line) for line in reversed(range(50))]
    assert frames(lines, 0xC00000FD) == kept
