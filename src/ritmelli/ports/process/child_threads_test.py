import sys
import threading
import time
from pathlib import Path
from queue import SimpleQueue

import pytest

import ritmelli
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
SETTLES = """
import pathlib, sys, time
sys.stdin.read()
time.sleep(0.3)
pathlib.Path(sys.argv[1]).touch()
"""
APP = """
import sys
from ritmelli.ports.process.child import open_child
python, runs, settles, settled = sys.argv[1:]
def tell(line):
    print(line, flush=True)
open_child([python, "-c", runs, "--source"], tell, tell, None)
open_child([python, "-c", settles, settled, "--voice-changer"], tell, tell, None)
sys.stdin.read()
"""
on_windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows jobs")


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
def test_an_app_killed_takes_the_program_of_a_source_and_lets_the_voice_changer_settle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import _winapi

    monkeypatch.setenv("PYTHONPATH", str(Path(ritmelli.__file__).parents[1]))
    settled = tmp_path / "settled"
    app = spawn([sys.executable, "-c", APP, PYTHON, RUNS, SETTLES, str(settled)])
    pid = int(app.stdout.readline())
    program = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, pid)
    app.kill()
    ended = _winapi.WaitForSingleObject(program, 2000)
    _winapi.CloseHandle(program)
    assert ended == _winapi.WAIT_OBJECT_0
    deadline = time.monotonic() + 3
    while not settled.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert settled.exists()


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
