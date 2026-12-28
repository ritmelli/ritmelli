import io
import runpy
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from socket import create_server
from typing import Any

import mutate
import pytest

TOOL = Path(__file__).with_name("mutate.py")
PYTEST_INI = TOOL.parents[2] / "pytest.ini"
KINDS = TOOL.parents[2] / "kinds.toml"
BEFORE = '''"""The planted module."""

NAMES = ("a", "b")


def check(path, items):
    if path in items:
        pass
    return path


LAST = (
    "a",
    "b",
)
CODES = {
    "a": 1,
}
'''
AFTER = '''"""The planted module, now with Água."""

NAMES = ("a", "b")
MORE = ["a", "b"]


def check(path, items):
    if path in items and path is not None:
        pass
    with contextlib.suppress(OSError), open(path) as handle:
        handle.read()
    try:
        return path < items >= path
    except OSError:
        return False
    return path


class Box:
    def size(self):
        return [len(self), True]


LAST = (
    "a",
    "【",
)
CODES = {
    "a": 1,
    "b": 2,
    "c": None,
}


def pick(items):
    while True:
        while items or None:
            items.pop()
        return [i for i in items if i] if items else None
'''
LISTED = """[[mutant]]
file = "src/pkg/mod.py"
function = "check"
change = "handle.read() -> pass"
why = "listed"

[[mutant]]
file = "src/pkg/mod.py"
function = "Box"
change = "True -> False"
why = "listed under the class, not the method"
"""
NEXT_TO_IT = """[[mutant]]
file = "src/pkg/mod.py"
function = "pick"
change = "items.pop() -> pass"
"""
SHOWN = """src/pkg/mod.py:4: <module>: MORE = ['a', 'b'] -> pass
src/pkg/mod.py:4: <module>: ['a', 'b'] -> ['b']
src/pkg/mod.py:4: <module>: ['a', 'b'] -> ['a']
src/pkg/mod.py:8: check: path in items and path is not None -> True
src/pkg/mod.py:8: check: path in items and path is not None -> False
src/pkg/mod.py:8: check: path in items and path is not None -> path is not None
src/pkg/mod.py:8: check: path in items and path is not None -> path in items
src/pkg/mod.py:8: check: path in items -> path not in items
src/pkg/mod.py:8: check: path is not None -> path is None
src/pkg/mod.py:10: check: contextlib.suppress(OSError) -> __import__('contextlib').nullcontext()
src/pkg/mod.py:10: check: contextlib.suppress(OSError) -> contextlib
src/pkg/mod.py:10: check: OSError -> *()
src/pkg/mod.py:10: check: path -> *()
src/pkg/mod.py:13: check: return path < items >= path -> pass
src/pkg/mod.py:13: check: path < items >= path -> path <= items >= path
src/pkg/mod.py:13: check: path < items >= path -> path < items > path
src/pkg/mod.py:14: check: OSError -> ()
src/pkg/mod.py:15: check: return False -> pass
src/pkg/mod.py:15: check: False -> True
src/pkg/mod.py:21: Box.size: return [len(self), True] -> pass
src/pkg/mod.py:21: Box.size: self -> *()
src/pkg/mod.py:21: Box.size: True -> False
src/pkg/mod.py:24: <module>: LAST = ('a', '【') -> pass
src/pkg/mod.py:24: <module>: ('a', '【') -> ('a',)
src/pkg/mod.py:28: <module>: CODES = {'a': 1, 'b': 2, 'c': None} -> pass
src/pkg/mod.py:28: <module>: {'a': 1, 'b': 2, 'c': None} -> {'a': 1, 'c': None}
src/pkg/mod.py:28: <module>: {'a': 1, 'b': 2, 'c': None} -> {'a': 1, 'b': 2}
src/pkg/mod.py:30: <module>: 2 -> 3
src/pkg/mod.py:36: pick: True -> False
src/pkg/mod.py:37: pick: items or None -> True
src/pkg/mod.py:37: pick: items or None -> False
src/pkg/mod.py:37: pick: items or None -> None
src/pkg/mod.py:37: pick: items or None -> items
src/pkg/mod.py:39: pick: return [i for i in items if i] if items else None -> pass
src/pkg/mod.py:39: pick: items -> True
src/pkg/mod.py:39: pick: items -> False
src/pkg/mod.py:39: pick: i -> True
"""
CALLS = 'def run(log):\n    log.append("b")\n    return [*log, "a"]\n'
FAILING = "def test_run():\n    assert False\n"
LEAVES_A_CHILD = """import subprocess
import sys


def test_run():
    sleep = [sys.executable, "-c", "import time; time.sleep(3)"]
    subprocess.Popen(sleep)
    assert False
"""
HOLDER = """import pathlib, socket, time
port, ready = pathlib.Path("port"), pathlib.Path("ready")
sock = socket.create_server(("127.0.0.1", int(port.read_text()) if port.exists() else 0))
port.write_text(str(sock.getsockname()[1]))
if not ready.exists():
    ready.touch()
    time.sleep(30)"""
LISTENER = f"""import faulthandler, os, signal, subprocess, sys
def test_listen():
    if os.path.exists("stall"): os.kill(os.getpgrp(), signal.SIGSTOP)
    if os.path.exists("kill"): faulthandler.register(signal.SIGUSR1)
    subprocess.check_call([sys.executable, "-c", {HOLDER!r}], start_new_session=True)"""
SLOW = "import time\n\n\ndef test_slow():\n    time.sleep(0.3)\n"
SAME = "def same(a, b):\n    for equal in [a == b]:\n        return int(equal)\n"
ABOVE = (
    "from pkg.demo.same import same\n\n\ndef test_same():\n    assert same(1, 1) == 1\n"
)
SAME_TIME_TEST = """import os
from pathlib import Path

os.utime(Path(__file__).with_name("same.py"), (0, 0))

import same


def test_same():
    assert same.same(1, 1) == 1
"""


@pytest.fixture(scope="module")
def planted(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    root = tmp_path_factory.mktemp("planted")
    others = [
        "src/m/b_measure.py",
        "conftest.py",
        "src/t/conftest.py",
        "tools/lint/ruff/E1/pr1.py",
    ]
    files = {
        "pytest.ini": PYTEST_INI.read_text("utf-8"),
        "kinds.toml": KINDS.read_text("utf-8"),
        "src/pkg/mod.py": BEFORE,
        "bad/calls.py": "def run(log):\n    return log\n",
        ".gitignore": "src/pkg/mod_test.py\n",
        "src/pkg/mod_test.py": FAILING,
        "src/t/a_test.py": "def test_x():\n    pass\n",
        "src/gone.py": "X = 1\n",
        "tools/mutation/equivalent.toml": LISTED,
        "src/pkg/equivalent.toml": NEXT_TO_IT,
    } | dict.fromkeys(others, "X = 1\n")
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(text.encode())
    for git in (["init", "-q"], ["add", "-A"], ["write-tree"]):
        done = subprocess.run(["git", *git], cwd=root, capture_output=True, check=True)
    changes = {
        "src/pkg/mod.py": AFTER,
        "bad/calls.py": CALLS,
        "bad/calls_measure.py": LEAVES_A_CHILD,
        "src/t/a_test.py": FAILING,
    } | dict.fromkeys(others, "X = True\n")
    for path, text in changes.items():
        (root / path).write_bytes(text.encode())
    (root / "src/gone.py").unlink()
    return root, done.stdout.decode().strip()


def every_change(root: Path, source: str) -> str:
    (root / "pytest.ini").write_bytes(PYTEST_INI.read_bytes())
    (root / "kinds.toml").write_bytes(KINDS.read_bytes())
    (root / "planted.py").write_text(source, "utf-8")
    lines = set(range(1, len(source.splitlines()) + 1))
    found = mutate.survivors(root, "planted.py", lines, set())
    return "".join(f"{line}\n" for line in found)


@pytest.mark.timeout(10)
def test_tests_ruff_cases_and_removed_files_are_left_out(
    planted: tuple[Path, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    limits: list[float] = []
    real: Callable[..., Any] = subprocess.run

    def run(*args: Any, timeout: float, **kwargs: Any) -> Any:
        limits.append(timeout)
        return real(*args, timeout=timeout, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    changed = sorted(mutate.changed(*planted))
    assert (changed, limits) == (["bad/calls.py", "src/pkg/mod.py"], [60.0])

    def nothing(root: Path, base: str) -> dict[str, set[int]]:
        return {}

    monkeypatch.setattr(mutate, "changed", nothing)
    assert mutate.main(*planted) == 0


@pytest.mark.timeout(10)
def test_each_change_on_a_changed_line_is_shown_unless_listed(
    planted: tuple[Path, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    written = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(written, encoding="cp1252"))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(sys, "argv", [str(TOOL), planted[1]])
    monkeypatch.chdir(planted[0])
    with pytest.raises(SystemExit) as done:
        runpy.run_path(str(TOOL), run_name="__main__")
    assert not list(tmp_path.iterdir())
    code = done.value.code
    failing = "bad/calls.py: the tests the check runs for it fail with no change\n"
    assert (written.getvalue().decode(), code) == (failing + SHOWN, 1)
    out, err = capfd.readouterr()
    assert (out, "FAILED bad/calls_measure.py::test_run" in err) == ("", True)
    assert (planted[0] / "src/pkg/mod.py").read_bytes() == AFTER.encode()


@pytest.mark.timeout(10)
def test_a_killed_mutant_of_the_size_and_time_of_the_run_before_is_not_shown(
    tmp_path: Path,
) -> None:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pytest.ini").write_bytes(PYTEST_INI.read_bytes())
    (tmp_path / "kinds.toml").write_bytes(KINDS.read_bytes())
    (tmp_path / "pkg/same.py").write_text(SAME, "utf-8")
    (tmp_path / "pkg/same_test.py").write_text(SAME_TIME_TEST, "utf-8")
    assert mutate.survivors(tmp_path, "pkg/same.py", {2}, set()) == []
    assert (tmp_path / "pkg/same.py").read_text("utf-8") == SAME.replace("==", "!=")


@pytest.mark.timeout(15)
def test_the_tests_of_the_folder_above_run_and_those_of_a_sibling_folder_do_not(
    tmp_path: Path,
) -> None:
    files = {
        "pytest.ini": PYTEST_INI.read_text("utf-8"),
        "kinds.toml": KINDS.read_text("utf-8"),
        "pkg/demo/same.py": SAME,
        "pkg/same_test.py": ABOVE,
        "pkg/sibling/sibling_test.py": FAILING,
    }
    for path, text in files.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, "utf-8")
    assert mutate.survivors(tmp_path, "pkg/demo/same.py", {2}, set()) == []


@pytest.mark.timeout(20)
def test_a_test_slower_than_pytest_ini_passes_and_a_run_past_the_limit_is_caught(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {
        "pytest.ini": "[pytest]\npython_files = *_test.py\ntimeout = 0.1\n",
        "kinds.toml": KINDS.read_text("utf-8"),
        "slow.py": "X = 1\n",
        "slow_test.py": SLOW,
    }
    for path, text in files.items():
        (tmp_path / path).write_text(text, "utf-8")
    assert mutate.survivors(tmp_path, "slow.py", set(), set()) == []

    (test := tmp_path / "slow_test.py").write_text(LISTENER, "utf-8")
    ready, wait = tmp_path / "ready", subprocess.Popen[bytes].wait

    def stalled(process: subprocess.Popen[bytes], timeout: float) -> None:
        monkeypatch.setattr(subprocess.Popen, "wait", wait)
        assert timeout == mutate.TESTS_TIMEOUT
        while not ready.exists():
            assert process.poll() is None
            time.sleep(0.01)
        if (tmp_path / "kill").exists():
            process.kill()
        raise subprocess.TimeoutExpired(process.args, timeout)

    monkeypatch.setattr(subprocess.Popen, "wait", stalled)
    caught = mutate.failure(tmp_path, [tmp_path / "slow_test.py"])
    assert caught == b"the tests ran past 120 s\n"
    assert mutate.failure(tmp_path, [test]) is None
    if sys.platform == "linux":
        for mode, err in (("stall", subprocess.TimeoutExpired), ("kill", RuntimeError)):
            (tmp_path / mode).touch()
            ready.unlink()
            with monkeypatch.context() as patch, pytest.raises(err):
                patch.setattr(subprocess.Popen, "wait", stalled)
                patch.setattr(mutate, "TESTS_TIMEOUT", 2)
                mutate.failure(tmp_path, [test])
            create_server(("127.0.0.1", int((tmp_path / "port").read_bytes()))).close()
            (tmp_path / mode).unlink()
        assert mutate.failure(tmp_path, [test]) is None
        interrupted_runs(test, monkeypatch, stalled)


def interrupted_runs(
    test: Path,
    monkeypatch: pytest.MonkeyPatch,
    stalled: Callable[[subprocess.Popen[bytes], float], None],
) -> None:
    tmp_path, wait = test.parent, subprocess.Popen[bytes].wait
    slow = tmp_path / "slow.py"
    original = slow.read_bytes()

    def wait_for_mutant(process: subprocess.Popen[bytes], timeout: float) -> int:
        if slow.read_bytes() == b"pass\n":
            stalled(process, timeout)
        return wait(process, timeout)

    test.write_text(
        """import os, time
from pathlib import Path
def test_run():
    if Path("slow.py").read_bytes().strip() == b"pass":
        Path("ran").touch()
        if os.getenv("CASE") in ("TERM", "USR1"):
            Path("ready").touch()
            time.sleep(6)""",
        "utf-8",
    )
    hook = """import os, signal, subprocess, sys
from pathlib import Path
case = os.getenv("CASE")
def cancel():
    Path("ready").touch()
    if os.read(0, 1) == b"":
        Path(case).touch()
def interrupt(event, args):
    if event == "subprocess.Popen" and case in ("pending", "launch"):
        Path("launched").touch()
        if case == "launch":
            cancel()
    if event == "os.kill" and args[1] == signal.SIGUSR1 and case != "pending":
        pid = args[0]
        if case == "launch":
            os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT)
            return
        subprocess.run(["kill", "-"+case, str(pid)], check=True)
        status = os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT)
        if status.si_code == os.CLD_KILLED and status.si_status == getattr(signal, "SIG"+case):
            Path(case).touch()
if Path("slow.py").read_bytes().strip() == b"pass":
    if sys.argv[0] == "-c" and case == "INT":
        Path(case).touch()
        os.kill(os.getpid(), signal.SIGINT)
    if sys.argv[1:2] == ["--pytest"] and case != "INT":
        if case == "early":
            Path(case).write_text(str(subprocess.Popen(["sleep", "30"]).pid))
            os.kill(os.getppid(), signal.SIGKILL)
            os.kill(os.getpid(), signal.SIGSTOP)
        else:
            sys.addaudithook(interrupt)
            if case == "pending":
                cancel()"""
    (tmp_path / "sitecustomize.py").write_text(hook, "utf-8")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    monkeypatch.setattr(mutate, "TESTS_TIMEOUT", 2)
    for marker in ("TERM", "USR1", "INT", "pending", "launch", "early"):
        monkeypatch.setenv("CASE", marker)
        slow.write_bytes(original)
        for name in ("ready", "ran", "launched"):
            (tmp_path / name).unlink(missing_ok=True)
        error = subprocess.TimeoutExpired if marker == "early" else RuntimeError
        message = "pytest cleanup" if marker == "early" else "pytest supervision failed"
        with monkeypatch.context() as patch, pytest.raises(error, match=message):
            if marker not in ("INT", "early"):
                patch.setattr(subprocess.Popen, "wait", wait_for_mutant)
            mutate.survivors(tmp_path, "slow.py", {1}, set())
        assert (tmp_path / marker).exists()
        assert (tmp_path / "ran").exists() == (marker in ("TERM", "USR1"))
        assert (tmp_path / "launched").exists() == (marker == "launch")
        assert slow.read_bytes() == b"pass\n"
    assert not Path("/proc", (tmp_path / "early").read_text("utf-8")).exists()


@pytest.mark.timeout(10)
def test_a_base_git_does_not_know_stops_the_step(planted: tuple[Path, str]) -> None:
    tool = [sys.executable, str(TOOL), "no-such-base"]
    done = subprocess.run(tool, cwd=planted[0], capture_output=True, encoding="utf-8")
    assert (done.stdout, done.returncode) == ("", 1)
