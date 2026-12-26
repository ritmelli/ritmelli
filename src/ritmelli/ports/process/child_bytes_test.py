import io
import queue
import subprocess
import sys
import threading
from collections.abc import Sequence
from unittest import mock

import pytest

from ritmelli.ports.process import child as process
from ritmelli.ports.process.child import (
    open_below_normal,
    open_child,
    spawn,
    spawn_below_normal,
)

EVERY_BYTE = "import sys; sys.stdout.buffer.write(bytes(range(256)))"
HOLD = "import os; os.read(0, 1)"
PRIORITY = """
import ctypes
kernel = ctypes.windll.kernel32
print(kernel.GetPriorityClass(ctypes.c_void_p(kernel.GetCurrentProcess())))
"""
OPENED = {"win32": (0x08000000, 0x80), "linux": (0, None)}
on_windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows flags")


@pytest.mark.timeout(5)
def test_the_output_comes_whole_as_the_bytes_the_child_wrote() -> None:
    child = spawn([sys.executable, "-c", EVERY_BYTE])
    assert child.stdout.read() == bytes(range(256))
    assert child.wait(1.0) == 0


@pytest.mark.timeout(5)
def test_kill_during_a_read_makes_the_read_return() -> None:
    child = spawn([sys.executable, "-c", HOLD])
    threading.Timer(0.1, child.kill).start()
    assert child.stdout.read() == b""


@pytest.mark.parametrize("platform", [pytest.param("win32", marks=on_windows), "linux"])
def test_spawn_opens_as_open_child_with_no_stderr(
    platform: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[dict[str, object]] = []

    class Popen:
        pid = 7
        stdin = stdout = stderr = io.BytesIO()

        def __init__(self, argv: Sequence[str], **options: object) -> None:
            opened.append(options)

        def wait(self, timeout: float | None) -> int:
            return 0

    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(subprocess, "Popen", Popen)
    monkeypatch.setattr(
        process, "windows_job", mock.Mock(return_value=None), raising=False
    )
    spawn([sys.executable])
    open_child([sys.executable], lambda _: None, lambda _: None, None)
    flags = [
        (options["creationflags"], getattr(options["startupinfo"], "dwFlags", None))
        for options in opened
    ]
    assert flags == [OPENED[platform]] * 2
    assert opened[0]["stderr"] == subprocess.DEVNULL
    assert [options["process_group"] for options in opened] == [None, 0]


@on_windows
def test_spawn_below_normal_opens_as_spawn_below_normal_priority(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    popen = mock.Mock()
    monkeypatch.setattr(subprocess, "Popen", popen)
    spawn_below_normal([sys.executable])
    options = popen.call_args.kwargs
    flags = (options["creationflags"], options["stderr"])
    assert flags == (0x08004000, subprocess.DEVNULL)


@on_windows
@pytest.mark.timeout(5)
def test_open_below_normal_starts_a_child_of_below_normal_priority() -> None:
    heard: queue.SimpleQueue[str | None] = queue.SimpleQueue()
    child = open_below_normal(
        [sys.executable, "-c", PRIORITY], heard.put, lambda _: None, None
    )
    assert heard.get(timeout=2) == "16384"
    assert child.wait(1.0) == 0
