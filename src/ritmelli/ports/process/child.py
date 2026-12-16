import contextlib
import ctypes
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import IO, cast

STARTF_FORCEOFFFEEDBACK = 0x80
PROCESS_TERMINATE = 0x1
BELOW_NORMAL_PRIORITY_CLASS = 0x4000


def terminate(pid: int) -> None:
    if sys.platform == "win32":
        kernel = ctypes.WinDLL("kernel32")
        handle = ctypes.c_void_p(kernel.OpenProcess(PROCESS_TERMINATE, False, pid))
        kernel.TerminateProcess(handle, 1)
        kernel.CloseHandle(handle)
    else:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)


class Child:
    def __init__(self, process: subprocess.Popen[bytes]) -> None:
        self._process = process
        self._input = cast(IO[bytes], process.stdin)
        self.stdout = cast(IO[bytes], process.stdout)
        self.pid = process.pid

    def send(self, line: str) -> None:
        self.write(f"{line}\n".encode())

    def write(self, data: bytes) -> None:
        self._input.write(data)
        self._input.flush()

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self._input.close()

    def kill(self) -> None:
        if self._process.poll() is None:
            terminate(self.pid)

    def wait(self, timeout: float) -> int | None:
        with contextlib.suppress(subprocess.TimeoutExpired):
            self._process.wait(timeout)
        return self._process.poll()


def _open(argv: Sequence[str], stderr: int, priority: int) -> subprocess.Popen[bytes]:
    program = Path(argv[0])
    if not program.is_absolute():
        raise ValueError(f"{program}: give the full path of the program")
    windows = sys.platform == "win32"
    pipe = subprocess.PIPE
    return subprocess.Popen(
        argv,
        cwd=program.parent,
        stdin=pipe,
        stdout=pipe,
        stderr=stderr,
        creationflags=subprocess.CREATE_NO_WINDOW | priority if windows else 0,
        startupinfo=(
            subprocess.STARTUPINFO(dwFlags=STARTF_FORCEOFFFEEDBACK) if windows else None
        ),
    )


def _text(raw: bytes) -> str:
    return raw.decode(errors="replace").rstrip("\r\n")


def _listen(
    process: subprocess.Popen[bytes],
    heard: Callable[[str | None], None],
    said: Callable[[str], None],
    timeout: float | None,
) -> Child:
    child = Child(process)
    errors = cast(IO[bytes], process.stderr)

    def hear() -> None:
        for raw in child.stdout:
            heard(_text(raw))
        heard(None)

    def tell() -> None:
        for raw in errors:
            said(_text(raw))

    def expire() -> None:
        try:
            process.wait(timeout)
        except subprocess.TimeoutExpired:
            terminate(process.pid)

    for target in (hear, tell) if timeout is None else (hear, tell, expire):
        threading.Thread(target=target, daemon=True).start()
    return child


def open_child(
    argv: Sequence[str],
    heard: Callable[[str | None], None],
    said: Callable[[str], None],
    timeout: float | None,
) -> Child:
    return _listen(_open(argv, subprocess.PIPE, 0), heard, said, timeout)


def open_below_normal(
    argv: Sequence[str],
    heard: Callable[[str | None], None],
    said: Callable[[str], None],
    timeout: float | None,
) -> Child:
    process = _open(argv, subprocess.PIPE, BELOW_NORMAL_PRIORITY_CLASS)
    return _listen(process, heard, said, timeout)


def app_argv(*args: str) -> list[str]:
    frozen = getattr(sys, "frozen", False)
    app = [sys.executable] if frozen else [sys.executable, "-m", "ritmelli.app"]
    return [*app, *args]


def spawn(argv: Sequence[str]) -> Child:
    return Child(_open(argv, subprocess.DEVNULL, 0))


def spawn_below_normal(argv: Sequence[str]) -> Child:
    return Child(_open(argv, subprocess.DEVNULL, BELOW_NORMAL_PRIORITY_CLASS))


def spawn_below_normal_with_stderr(argv: Sequence[str], timeout: float) -> Child:
    child = Child(_open(argv, subprocess.STDOUT, BELOW_NORMAL_PRIORITY_CLASS))

    def expire() -> None:
        child.wait(timeout)
        child.kill()

    threading.Thread(target=expire, daemon=True).start()
    return child
