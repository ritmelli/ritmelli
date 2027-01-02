import os
import runpy
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import mutate
import pytest
from mutate_test import FAILING, TOOL, every_change

PYTEST_INI = Path(__file__).parents[2] / "pytest.ini"
KINDS = (
    '[[kind]]\nname = "catalog"\n'
    'paths = ["planted/*/**", "src/ritmelli/audio/effects.py"]\n'
    '[[kind]]\nname = "sound"\npaths = ["src/ritmelli/audio/**"]\n'
)
CATALOG_TEST = "src/ritmelli/features/catalog_test.py"
PATHS = (
    "src/ritmelli/audio/effects.py",
    "planted/a/planted.py",
    "src/ritmelli/audio/device.py",
)
HOLD = """import sqlite3
import time

held = sqlite3.connect({lock!r}, timeout=0)
held.execute("begin exclusive")
print(flush=True)
time.sleep(60)
"""
LEAVES_A_HELPER = """import subprocess
import sys


def test_run():
    hold = [sys.executable, "-c", {hold!r}]
    held = subprocess.Popen(hold, stdout=subprocess.PIPE, start_new_session=True)
    assert held.stdout.readline()
"""
BOTH = """planted.py:1: <module>: X = 1 -> pass
planted.py:1: <module>: 1 -> 2
"""
WAITS_FOR_IT = "    open('held', 'x').close()\n    held.wait()\n"
NOT_READY = "same.py: the tests the check runs for it fail with no change\n"
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
STALLS = "import os, time\n(hasattr(os, 'fork') and os.fork()) or exec({hold!r})\ntime.sleep(60)"
SAME = "def same(a, b):\n    for equal in [a == b]:\n        return int(equal)\n"


def test_a_survivor_shows_before_a_run_stopped_at_the_next_mutant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "pytest.ini").write_bytes(PYTEST_INI.read_bytes())
    (tmp_path / "kinds.toml").write_text(KINDS, "utf-8")
    (tmp_path / "same.py").write_text(SAME, "utf-8")
    passing: list[None] = [None, None]

    def failure(root: Path, tests: list[Path]) -> None:
        if not passing:
            raise TimeoutError
        return passing.pop()

    monkeypatch.setattr(mutate, "failure", failure)
    shown = tmp_path / "shown"
    with shown.open("w", encoding="utf-8") as out:
        monkeypatch.setattr(sys, "stdout", out)
        with pytest.raises(TimeoutError):
            mutate.survivors(tmp_path, "same.py", {2, 3}, set())
        assert shown.read_text("utf-8") == "same.py:2: same: a == b -> a != b\n"


def test_a_file_the_catalog_kind_covers_runs_the_catalog_tests_and_another_does_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "pytest.ini").write_bytes(PYTEST_INI.read_bytes())
    (tmp_path / "kinds.toml").write_text(KINDS, "utf-8")
    for path in (*PATHS, CATALOG_TEST):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text("X = 1\n", "utf-8")
    ran: list[list[Path]] = []

    def failure(root: Path, tests: list[Path]) -> None:
        ran.append(tests)

    monkeypatch.setattr(mutate, "failure", failure)
    for path in PATHS:
        mutate.survivors(tmp_path, path, set(), set())
    catalog = [tmp_path / CATALOG_TEST]
    assert ran == [catalog, catalog, []]


@pytest.mark.timeout(20)
def test_a_helper_that_outlives_the_tests_does_not_hide_the_next_survivor(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    test = LEAVES_A_HELPER.format(hold=HOLD.format(lock=str(tmp_path / "lock")))
    (tmp_path / "planted_test.py").write_text(test, "utf-8")
    assert every_change(tmp_path, "X = 1\n") == BOTH
    assert capfd.readouterr() == (BOTH, "")


@pytest.mark.timeout(10)
@pytest.mark.parametrize(("code", "out"), [(130, ""), (143, NOT_READY)])
def test_a_signal_ends_an_open_run_and_waits_for_the_copy_to_be_removed(
    code: int,
    out: str,
    request: pytest.FixtureRequest,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    root, copies, lock = tmp_path / "root", tmp_path / "copies", str(tmp_path / "lock")
    helper = LEAVES_A_HELPER.format(hold=HOLD.format(lock=lock)) + WAITS_FOR_IT
    root.mkdir()
    copies.mkdir()
    (root / "pytest.ini").write_bytes(PYTEST_INI.read_bytes())
    (root / "kinds.toml").write_text(KINDS, "utf-8")
    (root / "same.py").write_text(SAME, "utf-8")
    (root / "same_test.py").write_text(FAILING if out else helper, "utf-8")
    for git in (["init", "-q"], ["add", "-A"]):
        subprocess.run(["git", *git], cwd=root, check=True)
    for number in (signal.SIGINT, signal.SIGTERM):
        request.addfinalizer(partial(signal.signal, number, signal.getsignal(number)))
    popen: Callable[..., Any] = subprocess.Popen
    cleanup = tempfile.TemporaryDirectory[str].cleanup
    close, sigterm = os.close, partial(signal.raise_signal, signal.SIGTERM)

    def opened(command: list[Any], **given: Any) -> Any:
        child = popen(command, **given)
        if mutate.CONTAINED in command and not out:
            assert given["process_group"] == 0
            while not [*copies.glob("*/held")]:
                time.sleep(0.01)
            with monkeypatch.context() as closing:
                closing.setattr(os, "close", lambda end=0: (close(end), sigterm()))
                signal.raise_signal(signal.SIGINT)
        return child

    def removed(folder: tempfile.TemporaryDirectory[str]) -> None:
        sigterm()
        cleanup(folder)

    monkeypatch.setattr(subprocess, "Popen", opened)
    monkeypatch.setattr(tempfile.TemporaryDirectory, "cleanup", removed)
    monkeypatch.setattr(tempfile, "tempdir", str(copies))
    monkeypatch.setattr(sys, "argv", [str(TOOL), EMPTY_TREE])
    monkeypatch.chdir(root)
    with pytest.raises(SystemExit) as done:
        runpy.run_path(str(TOOL), run_name="__main__")
    assert (done.value.code, [*copies.iterdir()]) == (code, [])
    assert capfd.readouterr().out == out
    sqlite3.connect(lock, timeout=0).execute("begin exclusive")


@pytest.mark.timeout(10)
def test_a_supervisor_that_breaks_or_stalls_stops_the_check_and_is_killed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    lock, tests = str(tmp_path / "lock"), [tmp_path / "same_test.py"]
    stalls = STALLS.format(hold=HOLD.format(lock=lock))
    monkeypatch.setattr(mutate, "CONTAINED", tmp_path / "planted.py")
    monkeypatch.setattr(mutate, "TESTS_TIMEOUT", 0.5)
    for source in ("raise SystemExit('broke')", stalls):
        (tmp_path / "planted.py").write_text(source, "utf-8")
        with pytest.raises(RuntimeError, match="a process of the tests may be left"):
            mutate.failure(tmp_path, tests)
    assert capfd.readouterr().err.split() == ["broke"]
    kill = getattr(os, "killpg", os.kill)
    spared = Mock(side_effect=ProcessLookupError)
    monkeypatch.setattr(os, "killpg", spared, raising=False)
    with pytest.raises(subprocess.TimeoutExpired):
        mutate.failure(tmp_path, tests)
    kill(*spared.call_args.args)
    sqlite3.connect(lock, timeout=2).execute("begin exclusive")
