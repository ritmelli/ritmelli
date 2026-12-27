import ctypes
import io
import os
import queue
import signal
import subprocess
import sys
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from unittest import mock

import pytest

from ritmelli.ports.process.child import open_child

ECHO = """
import os
import sys
for line in sys.stdin:
    print(line.strip(), flush=True)
sys.stderr.buffer.write(os.getcwd().encode() + bytes([32, 255, 10]))
"""
FOREVER = "import sys; sys.stdin.read()"
PID = 4242
HANDLE = 44
JOB = 88
REFUSES_A_JOB = {
    "CreateJobObjectW": JOB,
    "SetInformationJobObject": 1,
    "OpenProcess": HANDLE,
    "AssignProcessToJobObject": 0,
}
FLAGS = {"win32": (0x08000004, 0x80), "linux": (0, None)}
KILLS = {
    "win32": [
        ("WinDLL", "kernel32"),
        ("CreateJobObjectW", None, None),
        ("OpenProcess", mock.ANY, False, PID),
        ("SetInformationJobObject", JOB, mock.ANY, mock.ANY, mock.ANY),
        ("AssignProcessToJobObject", JOB, HANDLE),
        ("CloseHandle", HANDLE),
        ("CloseHandle", JOB),
        ("WinDLL", "kernel32"),
        ("OpenProcess", 0x800, False, PID),
        ("WinDLL", "ntdll"),
        ("NtResumeProcess", HANDLE),
        ("CloseHandle", HANDLE),
        ("WinDLL", "kernel32"),
        ("OpenProcess", 1, False, PID),
        ("TerminateProcess", HANDLE, 1),
        ("CloseHandle", HANDLE),
    ],
    "linux": [("kill", -PID, 9)],
}
windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows processes")


@pytest.mark.timeout(5)
def test_lines_come_in_order_without_the_break_and_the_end_as_none() -> None:
    heard: queue.SimpleQueue[str | None] = queue.SimpleQueue()
    said: queue.SimpleQueue[str] = queue.SimpleQueue()
    child = open_child([sys.executable, "-c", ECHO], heard.put, said.put, None)
    child.send("one")
    assert heard.get(timeout=1) == "one"
    child.send("two")
    child.close()
    assert [heard.get(timeout=1), heard.get(timeout=1)] == ["two", None]
    assert said.get(timeout=1) == f"{Path(sys.executable).parent} \ufffd"
    assert child.wait(1.0) == 0


@pytest.mark.timeout(5)
def test_send_to_a_child_that_quit_raises_and_close_still_passes() -> None:
    child = open_child(
        [sys.executable, "-c", "pass"], lambda _: None, lambda _: None, None
    )
    assert child.wait(1.0) == 0
    with pytest.raises(OSError):
        child.send("late")
    child.close()


@pytest.mark.timeout(5)
def test_the_timeout_and_kill_end_a_child_on_threads_that_let_the_app_exit() -> None:
    heard: queue.SimpleQueue[str | None] = queue.SimpleQueue()
    before = set(threading.enumerate())
    timed = open_child([sys.executable, "-c", FOREVER], heard.put, lambda _: None, 0.3)
    started = set(threading.enumerate()) - before
    assert [thread.daemon for thread in started] == [True, True, True]
    assert heard.get(timeout=1) is None
    assert isinstance(timed.wait(1.0), int)
    child = open_child([sys.executable, "-c", FOREVER], heard.put, lambda _: None, None)
    assert child.wait(0.05) is None
    child.kill()
    assert isinstance(child.wait(1.0), int)


def test_a_program_by_bare_name_is_refused() -> None:
    with pytest.raises(ValueError, match="full path"):
        open_child(["python", "-c", "pass"], lambda _: None, lambda _: None, None)


@pytest.mark.parametrize("platform", [pytest.param("win32", marks=windows), "linux"])
def test_the_flags_and_the_kill_on_linux_and_on_a_windows_that_refuses_the_job(
    platform: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[dict[str, object]] = []
    calls: list[tuple[object, ...]] = []

    class Popen:
        pid = PID
        returncode: int | None = None
        stdin = stdout = stderr = io.BytesIO()

        def __init__(self, argv: Sequence[str], **options: object) -> None:
            opened.append(options)

        def poll(self) -> int | None:
            return self.returncode

        def wait(self, timeout: float | None) -> int:
            return 0

    class Kernel:
        def __init__(self, name: str) -> None:
            calls.append(("WinDLL", name))

        def __getattr__(self, name: str) -> Callable[..., int]:
            def call(*given: object) -> int:
                calls.append((name, *[getattr(each, "value", each) for each in given]))
                return REFUSES_A_JOB.get(name, 0)

            return call

    def kill(pid: int, sig: int) -> None:
        calls.append(("kill", pid, sig))
        raise ProcessLookupError

    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(subprocess, "Popen", Popen)
    monkeypatch.setattr(ctypes, "WinDLL", Kernel, raising=False)
    monkeypatch.setattr(os, "kill", kill)
    monkeypatch.setattr(signal, "SIGKILL", 9, raising=False)
    child = open_child([sys.executable], lambda _: None, lambda _: None, None)
    child.kill()
    Popen.returncode = 0
    child.kill()
    [options] = opened
    startup = getattr(options["startupinfo"], "dwFlags", None)
    assert (options["creationflags"], startup) == FLAGS[platform]
    assert calls == KILLS[platform]
