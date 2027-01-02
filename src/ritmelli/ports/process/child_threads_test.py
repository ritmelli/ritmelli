import subprocess
import sys
import threading
import time
from pathlib import Path
from queue import SimpleQueue
from typing import Any

import pytest

import ritmelli
from ritmelli.ports.process import child as process
from ritmelli.ports.process import windows_job
from ritmelli.ports.process.child import Child, open_child, spawn
from ritmelli.ports.process.child_exit_test import PYTHON, lived
from ritmelli.ports.process.child_test import FOREVER

RUNS = """
import subprocess, sys
held = [sys.executable, "-c", "import time; time.sleep(9)"]
program = subprocess.Popen(held, stdout=sys.stdout)
print(program.pid, flush=True)
program.wait()
"""
LEAVES = """
import subprocess, sys
held = [sys.executable, "-c", "import time; time.sleep(9)"]
quiet = subprocess.DEVNULL
print(subprocess.Popen(held, stdout=quiet, stderr=quiet).pid, flush=True)
sys.stdin.read()
"""
MARKS = """
import pathlib, sys
pathlib.Path(sys.argv[1]).touch()
"""
SETTLES = """
import pathlib, sys, time
print("runs", flush=True)
sys.stdin.read()
time.sleep(0.3)
pathlib.Path(sys.argv[1]).touch()
"""
APP = """
import queue, sys
from ritmelli.ports.process.child import open_child
python, runs, settles, *settled = sys.argv[1:]
def tell(line):
    print(line, flush=True)
heard = queue.SimpleQueue()
for file, mode in zip(settled, ("--voice-changer", "--session")):
    open_child([python, "-c", settles, file, mode], heard.put, tell, None)
    heard.get()
open_child([python, "-c", runs, "--source"], tell, tell, None)
sys.stdin.read()
"""
on_windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows jobs")


def came(file: Path, limit: float) -> bool:
    deadline = time.monotonic() + limit
    while not file.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    return file.exists()


@pytest.mark.timeout(5)
def test_a_child_with_no_timeout_has_no_thread_that_only_waits_for_its_end() -> None:
    before = set(threading.enumerate())
    child = open_child(
        [sys.executable, "-c", FOREVER], lambda _: None, lambda _: None, None
    )
    started = set(threading.enumerate()) - before
    child.kill()
    assert len(started) == 2


@pytest.mark.timeout(10)
def test_a_child_that_the_app_kills_takes_the_program_it_runs_with_it() -> None:
    heard = SimpleQueue[str | None]()
    child = open_child([PYTHON, "-c", RUNS], heard.put, lambda _: None, None)
    assert heard.get(timeout=5)
    child.kill()
    assert heard.get(timeout=2) is None


@on_windows
@pytest.mark.timeout(10)
def test_an_app_killed_takes_a_source_program_and_lets_voice_changer_and_session_settle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import _winapi

    monkeypatch.setenv("PYTHONPATH", str(Path(ritmelli.__file__).parents[1]))
    settled = [tmp_path / "voice_changer", tmp_path / "session"]
    app = spawn([sys.executable, "-c", APP, PYTHON, RUNS, SETTLES, *map(str, settled)])
    pid = int(app.stdout.readline())
    program = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, pid)
    app.kill()
    ended = _winapi.WaitForSingleObject(program, 2000)
    _winapi.CloseHandle(program)
    assert ended == _winapi.WAIT_OBJECT_0
    assert [came(file, 3) for file in settled] == [True, True]


@on_windows
@pytest.mark.timeout(10)
def test_the_job_of_a_child_that_ended_closes_and_takes_a_program_left_in_it() -> None:
    import _winapi

    heard, programs = SimpleQueue[str | None](), list[int]()

    def end(child: Child) -> None:
        pid = int(heard.get(timeout=5) or 0)
        programs.append(_winapi.OpenProcess(_winapi.SYNCHRONIZE, False, pid))
        child.close()

    lived([LEAVES], end, heard.put)
    ended = _winapi.WaitForSingleObject(programs[0], 2000)
    _winapi.CloseHandle(programs[0])
    assert ended == _winapi.WAIT_OBJECT_0


@on_windows
@pytest.mark.timeout(10)
def test_a_child_whose_job_comes_late_opens_no_program_out_of_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    running, job = tmp_path / "running", process.windows_job

    def late(pid: int) -> windows_job.WindowsJob | None:
        came(running, 1)
        return job(pid)

    monkeypatch.setattr(process, "windows_job", late)
    heard = SimpleQueue[str | None]()
    launched = [sys.executable, "-c", MARKS + RUNS, str(running)]
    child = open_child(launched, heard.put, lambda _: None, None)
    assert heard.get(timeout=5)
    child.kill()
    assert heard.get(timeout=2) is None


@on_windows
@pytest.mark.timeout(10)
def test_a_child_that_does_not_get_to_run_ends_and_its_open_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = list[subprocess.Popen[Any]]()
    popen = subprocess.Popen

    def spy(*args: Any, **options: Any) -> subprocess.Popen[Any]:
        opened.append(popen(*args, **options))
        return opened[-1]

    def interrupted(_: int) -> None:
        raise KeyboardInterrupt

    argv = [sys.executable, "-c", FOREVER]
    monkeypatch.setattr(subprocess, "Popen", spy)
    monkeypatch.setattr(windows_job, "PROCESS_SUSPEND_RESUME", 0x1000)
    with pytest.raises(OSError, match="0xc0000022"):
        open_child(argv, lambda _: None, lambda _: None, None)
    monkeypatch.setattr(process, "windows_job", interrupted)
    with pytest.raises(KeyboardInterrupt):
        open_child(argv, lambda _: None, lambda _: None, None)
    assert [child.returncode for child in opened] == [1, 1]
    pipes = [(child.stdin, child.stdout, child.stderr) for child in opened]
    assert all(pipe and pipe.closed for three in pipes for pipe in three)
