"""Runs the tests of one case for mutate.py. It prints their exit code, or None when
they ran past the limit, only after every process they left is gone. mutate.py holds the
other end of its standard input: when that closes, on a stop or because mutate.py died,
the tests end too."""

import contextlib
import ctypes
import io
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Generator
from pathlib import Path

from ritmelli.ports.process.windows_job import let_run, windows_job

ADOPT_ORPHANS = 36
CREATE_SUSPENDED = 0x4
JOB_ACCOUNTING = 1
JOB_ACCOUNTING_SIZE = 12
ACTIVE_PROCESSES = 10


@contextlib.contextmanager
def contained(command: list[str]) -> Generator[subprocess.Popen[bytes]]:
    """Opens the command. At the end it kills what is left of the command and of every
    process that came from it, also one that left its group, and waits for each."""
    if sys.platform != "win32":
        if ctypes.CDLL(None).prctl(ADOPT_ORPHANS, 1):
            raise OSError("Linux did not hand over the orphans of the tests")
        yield subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=sys.stderr)
        children = Path("/proc/thread-self/children")
        with contextlib.suppress(ChildProcessError):
            while True:
                for pid in children.read_bytes().split():
                    os.kill(int(pid), signal.SIGKILL)
                os.wait()
        return
    child = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=sys.stderr,
        creationflags=CREATE_SUSPENDED,
    )
    job = windows_job(child.pid)
    if job is None:
        child.kill()
        raise OSError("Windows refused the job of the tests")
    let_run(child.pid)
    yield child
    job.end()
    kernel = ctypes.WinDLL("kernel32")
    counts = (ctypes.c_uint32 * JOB_ACCOUNTING_SIZE)()
    asked = (job.handle, JOB_ACCOUNTING, counts, ctypes.sizeof(counts), None)
    while not kernel.QueryInformationJobObject(*asked) or counts[ACTIVE_PROCESSES]:
        pass


def end_with_mutate(child: subprocess.Popen[bytes]) -> None:
    os.read(sys.stdin.fileno(), io.DEFAULT_BUFFER_SIZE)
    child.kill()


def main(limit: float, command: list[str]) -> None:
    with contained(command) as child:
        threading.Thread(target=end_with_mutate, args=(child,), daemon=True).start()
        with contextlib.suppress(subprocess.TimeoutExpired):
            child.wait(limit)
        code = child.poll()
    print(code)


if __name__ == "__main__":
    main(float(sys.argv[1]), sys.argv[2:])
