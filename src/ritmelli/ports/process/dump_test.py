from queue import SimpleQueue
from threading import Thread
from typing import Any
from unittest import mock

import pytest

from ritmelli.diagnostics import calls
from ritmelli.diagnostics.calls_test import Told
from ritmelli.diagnostics.trace import MOST_FRAMES
from ritmelli.ports.process.child import EXIT_S, Child
from ritmelli.ports.process.child_exit_test import CRASHED, SAYS, lived
from ritmelli.ports.process.dump import Dump
from ritmelli.reports.allowlist_test import SECRETS
from ritmelli.reports.trace_test import frame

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
SAYS_AND_EXITS = f"{SAYS}; sys.exit(int(sys.argv[3]))"
SAYS_AND_HANGS = f"{SAYS}; sys.stdin.read()"
CURRENT = "Current thread 0x00001a2b (most recent call first):"
WAITS = [
    "Thread 0x00002f1c (most recent call first):",
    '  File "threading.py", line 359 in wait',
    "",
]
HALF = "half a line, then"
WAITS_AFTER_HALF_A_LINE = [f"{HALF} {WAITS[0]}", *WAITS[1:]]
OTHER = {"file": "other", "function": "other", "line": 0, "ours": False}
NAMED_BY_PYTHON = {
    "page error": 0xC0000006,
    "float divide by zero": 0xC000008E,
    "float overflow": 0xC0000091,
    "integer overflow": 0xC0000095,
    "int divide by zero": 0xC0000094,
}


def call(file: str, function: str, line: int) -> str:
    return f'  File "{file}", line {line} in {function}'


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
            "frames": [frame("<string>", name, line) for name, line in stack],
            "causes": [],
            "numbers": {"exit": CRASHED},
        },
    }
    recorded.clear()
    lived([CRASHES, "--voice-changer"], lambda _: None)
    assert [told["process"] for told in recorded] == ["voice_changer"] * 2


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
        assert [joined.args[1:] for joined in join.call_args_list] == [(EXIT_S,)]
        child.close()

    spy = mock.patch.object(Thread, "join", autospec=True, side_effect=Thread.join)
    with spy as join:
        lived([HOLDS + CRASHES, "--source"], held, lambda _: first.append(told.empty()))
    assert first == [True]


@pytest.mark.timeout(10)
def test_the_stack_counts_for_an_abort_and_never_for_a_child_that_went_on(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    half = f"{HALF} Fatal Python error: Aborted"
    stack = ["", CURRENT, call("app.py", "main", 9)]
    aborted = "\n".join([half, *stack])
    caught = "\n".join(["Windows fatal exception: access violation", *stack])
    began, waits, join = SimpleQueue[str](), SimpleQueue[bool](), Thread.join

    def joined(thread: Thread, timeout: float | None = None) -> None:
        if timeout == EXIT_S:
            waits.put(True)
        join(thread, timeout)

    def hold_until_awaited(line: str) -> None:
        if line == half:
            began.put(line)
            assert waits.get(timeout=5)

    def begin(_: Child) -> None:
        assert began.get(timeout=5) == half

    def expire(child: Child) -> None:
        begin(child)
        child.kill("late")

    lived([SAYS_AND_EXITS, "--source", aborted, "0"], lambda _: None)
    assert recorded == []
    lived([SAYS_AND_EXITS, "--source", caught, "70"], lambda _: None)
    [ended] = recorded
    assert (ended["kind"], ended["opens"]) == ("child", True)
    assert ended["numbers"]["exit"] == 70
    recorded.clear()
    monkeypatch.setattr(Thread, "join", joined)
    lived([SAYS_AND_EXITS, "--source", aborted, "3"], begin, said=hold_until_awaited)
    lived([SAYS_AND_HANGS, "--analyze", aborted], expire, said=hold_until_awaited)
    told = [(each["kind"], each["opens"]) for each in recorded]
    assert told == [("child", False), ("fault", True)] * 2
    assert recorded[2]["numbers"]["late"] == 1


def test_the_frames_are_of_the_thread_that_crashed_with_no_folder_of_the_pc() -> None:
    lines = [
        f"{HALF} Windows fatal exception: access violation",
        "",
        *WAITS,
        CURRENT,
        call(r"C:\Users\fulano\Lib\site-packages\numpy\_core\_methods.py", "_sum", 52),
        *(call(rf"C:\{each}\play.py", "play", 3) for each in SECRETS),
        call(r"ritmelli\ports\analysis\child.py", "Nome Secreto", 7),
        "  File ???, line ??? in ???",
        call(r"ritmelli\ports\analysis\child.py", "loudness", 96),
        call(r"http\server.py", "do_GET", 679),
        call(r"yt_dlp\YoutubeDL.py", "__extract_info", 1687),
        call("app.py", "<module>", 240),
    ]
    crashed = [
        frame("app.py", "<module>", 240, ours=True),
        frame("yt_dlp/YoutubeDL.py", "__extract_info", 1687),
        frame("http/server.py", "do_GET", 679),
        frame("ports/analysis/child.py", "loudness", 96, ours=True),
        OTHER,
        OTHER,
        *[frame("other", "play", 3)] * len(SECRETS),
        frame("numpy/_core/_methods.py", "_sum", 52),
    ]
    assert frames(lines, 0xC0000005) == crashed
    for after in (
        ["", *WAITS],
        ["", *WAITS_AFTER_HALF_A_LINE],
        ["half a line", *WAITS_AFTER_HALF_A_LINE],
    ):
        assert frames([*lines, *after], 0xC0000005) == crashed


def test_an_exception_counts_only_when_the_child_ended_with_its_code() -> None:
    stack = ["", CURRENT, call("a.py", "caught", 1), ""]
    for name, code in NAMED_BY_PYTHON.items():
        said = [f"Windows fatal exception: {name}", *stack]
        assert frames(said, code) == [frame("a.py", "caught", 1)]
    caught = ["Windows fatal exception: int divide by zero", *stack]
    heap = ["Windows fatal exception: code 0xc0000374", "", CURRENT]
    ends = [*heap, call("b.py", "ends", 2)]
    assert frames(caught, 0xC0000409) is None
    assert frames([*caught, *ends], 0xC0000374) == [frame("b.py", "ends", 2)]
    unknown_to_python = [*caught, heap[0], "", *WAITS]
    assert frames(unknown_to_python, 0xC0000374) is None
    assert frames(stack, 0xC0000094) is None
    no_header = [*caught[:-1], "Fatal Python error: Aborted", "", WAITS[1]]
    assert frames(no_header, 3) is None
    broken = [heap[0], "", f"{HALF} {CURRENT}", "", call("b.py", "ends", 2)]
    assert frames(broken, 0xC0000374) == [frame("b.py", "ends", 2)]
    around = [*broken[:-1], f"{HALF} {broken[-1]}", "", call("b.py", "asks", 5)]
    asked = [frame("b.py", "asks", 5), frame("b.py", "ends", 2)]
    assert frames(around, 0xC0000374) == asked


def test_a_deep_stack_keeps_the_calls_nearest_to_the_crash() -> None:
    deep = [call("a.py", "again", line) for line in range(2 * MOST_FRAMES)]
    lines = ["Windows fatal exception: stack overflow", "", CURRENT, *deep]
    kept = [frame("a.py", "again", line) for line in reversed(range(MOST_FRAMES))]
    assert frames(lines, 0xC00000FD) == kept
