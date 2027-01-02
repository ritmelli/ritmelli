import contextlib
import ctypes
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import IO, Literal, LiteralString, cast

from ritmelli import diagnostics
from ritmelli.ports.process.dump import Dump
from ritmelli.ports.process.windows_job import WindowsJob, let_run, windows_job

STARTF_FORCEOFFFEEDBACK = 0x80
PROCESS_TERMINATE = 0x1
BELOW_NORMAL_PRIORITY_CLASS = 0x4000
CREATE_SUSPENDED = 0x4
NATIVE = 0xC0000000
RAISED = 70
EXIT_S = 1.0
OUTLIVES_THE_APP: dict[str, LiteralString] = {
    "--voice-changer": "voice_changer",
    "--session": "session",
}
PROCESS_OF: dict[str, LiteralString] = {
    "--source": "source",
    "--analyze": "analysis",
    **OUTLIVES_THE_APP,
}
Cause = Literal["app", "late", "frozen", "gone"]


def limit_of(cause: Cause | None) -> dict[str, float]:
    """The time limit that ended a child, as a number of its record."""
    return {cause: 1} if cause in ("late", "frozen") else {}


def _with_programs(pid: int, alone: bool) -> int | WindowsJob:
    """What ends a child with each program it runs: its job on Windows, or its pid alone
    when Windows refuses the job, and minus its pid on Linux, for its process group. On
    Windows a child that gets a job opened suspended and runs only now: the python.exe
    of a virtual environment opens the real one at once, and what opens before the job
    stays out of it."""
    if sys.platform != "win32":
        return -pid
    if alone:
        return pid
    target = windows_job(pid) or pid
    let_run(pid)
    return target


def terminate(target: int | WindowsJob) -> None:
    if isinstance(target, WindowsJob):
        target.end()
    elif sys.platform == "win32":
        kernel = ctypes.WinDLL("kernel32")
        handle = ctypes.c_void_p(kernel.OpenProcess(PROCESS_TERMINATE, False, target))
        kernel.TerminateProcess(handle, 1)
        kernel.CloseHandle(handle)
    else:
        with contextlib.suppress(ProcessLookupError):
            os.kill(target, signal.SIGKILL)


def broke(code: int) -> bool:
    """Whether a process that exited with code broke: a crash in native code, which
    Linux gives as a negative number, or RAISED, the code kept for an error that none of
    its code caught."""
    return code < 0 or code >= NATIVE or code == RAISED


def broke_by_itself(code: int, limit: dict[str, float]) -> bool:
    """Whether a child broke and no time limit ended it, which is worth a report."""
    return broke(code) and not limit


class Child:
    """A process that the app opened. Its cause is why the app ended it: app, on
    purpose; late, past its time limit; frozen, with no output for too long; or gone,
    when it seemed to have ended already. Its target is what a kill ends: its process
    alone, or with each program it runs."""

    def __init__(self, process: subprocess.Popen[bytes]) -> None:
        self.born = time.monotonic()
        self.cause: Cause | None = None
        self._process = process
        self._input = cast(IO[bytes], process.stdin)
        self.stdout = cast(IO[bytes], process.stdout)
        self.pid = process.pid
        self.target: int | WindowsJob = process.pid

    def send(self, line: str) -> None:
        self.write(f"{line}\n".encode())

    def write(self, data: bytes) -> None:
        self._input.write(data)
        self._input.flush()

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self._input.close()

    def kill(self, cause: Cause = "app") -> None:
        """The first cause stays."""
        if self._process.poll() is None:
            self.cause = self.cause or cause
            terminate(self.target)

    def wait(self, timeout: float) -> int | None:
        with contextlib.suppress(subprocess.TimeoutExpired):
            self._process.wait(timeout)
        return self._process.poll()

    def follow(self, *threads: threading.Thread) -> None:
        """Starts them. If one does not start, nobody else would end the child."""
        try:
            for thread in threads:
                thread.start()
        except Exception:
            self.kill()
            self.close()
            raise


def _open(
    argv: Sequence[str], stderr: int, priority: int, group: int | None = None
) -> subprocess.Popen[bytes]:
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
        process_group=group,
    )


def _open_with_programs(
    argv: Sequence[str], priority: int, alone: bool
) -> tuple[subprocess.Popen[bytes], Child]:
    """A child of OUTLIVES_THE_APP is alone: it runs no program and gets no job, so with
    the app gone it settles before it ends. The voice changer gives the microphone its
    voice back, and a session tells the relay that the app left. No other child stays
    suspended: one that does not get to run is ended, and its open fails."""
    flags = priority if alone else priority | CREATE_SUSPENDED
    process = _open(argv, subprocess.PIPE, flags, group=0)
    try:
        child = Child(process)
        child.target = _with_programs(child.pid, alone)
    except BaseException:
        process.kill()
        with process:
            raise
    return process, child


def _text(raw: bytes) -> str:
    return raw.decode(errors="replace").rstrip("\r\n")


def _tell_end(
    process: LiteralString,
    child: Child,
    cause: Cause | None,
    teller: threading.Thread,
    dump: Dump,
) -> None:
    """With the Python stack of its crash, the fault opens the report in place of the
    child, whose record has only numbers. Another process can hold the stderr open, so
    the wait for the rest of it has a limit."""
    code = child.wait(EXIT_S)
    if not code or cause == "app":
        return
    seconds = time.monotonic() - child.born
    limit = limit_of(cause)
    teller.join(EXIT_S)
    fault = dump.fault(code)
    diagnostics.child(
        process,
        opens=broke_by_itself(code, limit) and fault is None,
        seconds=seconds,
        exit=code,
        pid=child.pid,
        **limit,
    )
    diagnostics.passed(process, fault)


def _listen(
    argv: Sequence[str],
    priority: int,
    heard: Callable[[str | None], None],
    said: Callable[[str], None],
    timeout: float | None,
) -> Child:
    """Whoever hears the end of the output kills the child at once, at times before a
    child that crashed has its exit code. So the cause is read before that."""
    name: LiteralString | None = next(
        (PROCESS_OF[arg] for arg in argv if arg in PROCESS_OF), None
    )
    alone = name in OUTLIVES_THE_APP.values()
    process, child = _open_with_programs(argv, priority, alone)
    dump = Dump()
    errors = cast(IO[bytes], process.stderr)

    def hear() -> None:
        for raw in child.stdout:
            heard(_text(raw))
        cause = child.cause
        heard(None)
        if name is not None:
            _tell_end(name, child, cause, teller, dump)

    def tell() -> None:
        for raw in errors:
            line = _text(raw)
            if name is None or not diagnostics.relayed(name, line):
                dump.read(line)
                said(line)

    def expire() -> None:
        try:
            process.wait(timeout)
        except subprocess.TimeoutExpired:
            child.kill("late")

    teller = threading.Thread(target=tell, daemon=True)
    others = (hear,) if timeout is None else (expire, hear)
    child.follow(teller, *(threading.Thread(target=t, daemon=True) for t in others))
    return child


def open_child(
    argv: Sequence[str],
    heard: Callable[[str | None], None],
    said: Callable[[str], None],
    timeout: float | None,
) -> Child:
    return _listen(argv, 0, heard, said, timeout)


def open_below_normal(
    argv: Sequence[str],
    heard: Callable[[str | None], None],
    said: Callable[[str], None],
    timeout: float | None,
) -> Child:
    return _listen(argv, BELOW_NORMAL_PRIORITY_CLASS, heard, said, timeout)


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
        child.kill("late")

    threading.Thread(target=expire, daemon=True).start()
    return child
